"""Tool registry: loads schemas/tools.json and dispatches all agent tools."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from course_paper_writer.config import Settings
from course_paper_writer.profile_store import ProfileStore
from course_paper_writer.prompts import STAGE_ACTIVE_SPECIALIST_SKILLS, PromptManager
from course_paper_writer.state import PRIMARY_SCENARIOS, SessionState, SQLiteSessionStore
from course_paper_writer.tools.academic_search import search_academic_literature
from course_paper_writer.tools.brief_parser import apply_parsed_brief_to_state, parse_assignment_brief
from course_paper_writer.tools.data_profiler import profile_dataset
from course_paper_writer.tools.exporter import export_document
from course_paper_writer.tools.file_parser import parse_file
from course_paper_writer.tools.isolated_reviewer import run_isolated_review, sync_audit_gates_from_issues
from course_paper_writer.tools.pptx_exporter import export_defense_pptx
from course_paper_writer.tools.python_sandbox import run_python_sandbox
from course_paper_writer.tools.ref_verifier import verify_references_batch
from course_paper_writer.tools.textbook_search import import_textbook_to_session, search_online_textbooks
from course_paper_writer.tools.web_search import search_web


_TABULAR_EXTENSIONS = {".csv", ".tsv", ".xlsx", ".xls"}


class ToolRegistry:
    """Single source of truth mapping schemas/tools.json to async Python handlers."""

    def __init__(
        self,
        settings: Settings,
        prompts: PromptManager,
        store: SQLiteSessionStore,
    ) -> None:
        self.settings = settings
        self.prompts = prompts
        self.store = store
        self.profiles = ProfileStore(settings.db_path)
        self._openai_tools = self._load_openai_schemas()

    def _load_openai_schemas(self) -> list[dict[str, Any]]:
        schema_path = self.settings.schemas_dir / "tools.json"
        raw = json.loads(schema_path.read_text(encoding="utf-8"))
        return [
            {
                "type": "function",
                "function": {
                    "name": item["name"],
                    "description": item["description"],
                    "parameters": item["parameters"],
                },
            }
            for item in raw["tools"]
        ]

    @property
    def openai_tools(self) -> list[dict[str, Any]]:
        return self._openai_tools

    def _allowed_read_roots(self, session_id: str) -> list[Path]:
        session_upload = self.settings.uploads_dir / session_id
        session_sandbox = self.settings.sandbox_dir / session_id
        return [
            session_upload,
            self.settings.uploads_dir,
            session_sandbox,
            self.settings.exports_dir,
            self.settings.project_root,
        ]

    def _find_unprofiled_tabular_files(self, state: SessionState, input_files: Any = None) -> list[str]:
        """Detect session or sandbox tabular datasets that have not yet been profiled via profile_dataset."""
        profiled = {item.strip().lower() for item in state.profiled_datasets if item.strip()}
        candidates: list[str] = []

        if isinstance(input_files, list):
            for raw in input_files:
                raw_str = str(raw or "").strip()
                if not raw_str:
                    continue
                p = Path(raw_str)
                if p.suffix.lower() in _TABULAR_EXTENSIONS:
                    candidates.append(p.name)

        session_upload = self.settings.uploads_dir / state.session_id
        if session_upload.is_dir():
            for p in sorted(session_upload.iterdir()):
                if p.is_file() and p.suffix.lower() in _TABULAR_EXTENSIONS:
                    candidates.append(p.name)

        unprofiled: list[str] = []
        for name in candidates:
            low = name.lower()
            if low not in profiled and name not in unprofiled:
                unprofiled.append(name)
        return unprofiled

    @staticmethod
    def _check_early_export_gate(state: SessionState, args: dict[str, Any]) -> dict[str, Any] | None:
        """Block premature final exports while still in intake with an active brief/rubric but zero outline."""
        if bool(args.get("bypass_stage_gate", False)):
            return None
        if (
            state.stage == "intake"
            and not state.outline_sections
            and state.scenario != "polish_and_defense"
            and (state.assignment_brief is not None or bool(state.rubric_items))
        ):
            return {
                "ok": False,
                "stage_blocked": True,
                "stage": state.stage,
                "error": (
                    "阶段门禁拦截：当前仍处于立项采集阶段（intake）且尚未确认章节大纲（outline_sections），"
                    "不能跳过大纲与正文撰写直接导出成品。请先与学生确认学科大类与章节大纲，推进至 drafting/auditing 阶段后再导出。"
                ),
            }
        return None

    def preview_export_target(
        self, args: dict[str, Any], session_id: str, tool_name: str = "document_exporter"
    ) -> Path:
        """Resolve where document_exporter or export_defense_pptx would write so approval UI detects overwrites."""
        from course_paper_writer.tools.exporter import _resolve_output_path

        exports_dir = self.settings.exports_dir / session_id
        if tool_name == "export_defense_pptx":
            out_path = _resolve_output_path(str(args.get("output_path", "defense_slides.pptx")), exports_dir)
            if out_path.suffix.lower() != ".pptx":
                out_path = out_path.with_suffix(".pptx")
            return out_path
        target_format = str(args.get("target_format", "docx")).lower()
        out_path = _resolve_output_path(str(args.get("output_path", f"output.{target_format}")), exports_dir)
        expected_ext = f".{target_format}"
        if out_path.suffix.lower() != expected_ext:
            out_path = out_path.with_suffix(expected_ext)
        return out_path

    async def execute(self, name: str, args: dict[str, Any], state: SessionState) -> dict[str, Any]:
        self.settings.ensure_dirs()

        if name == "load_skill":
            skill_name = args.get("skill_name")
            reference = str(args.get("reference") or "").strip()
            try:
                if reference.lower() == "list":
                    refs = self.prompts.list_skill_references(skill_name)
                    return {
                        "ok": True,
                        "skill_name": skill_name,
                        "source_skills": list(self.prompts.get_source_skills(skill_name)),
                        "reference_count": len(refs),
                        "available_references": refs,
                    }
                if reference:
                    canonical_ref, ref_text = self.prompts.load_skill_reference(skill_name, reference)
                    state.mark_skill_loaded(skill_name)
                    pinned_now = False
                    if (
                        skill_name not in PRIMARY_SCENARIOS
                        and skill_name not in STAGE_ACTIVE_SPECIALIST_SKILLS.get(state.stage, frozenset())
                    ):
                        state.pinned_skill = skill_name
                        pinned_now = True
                    self.store.save_state(state)
                    ref_res: dict[str, Any] = {
                        "ok": True,
                        "skill_name": skill_name,
                        "reference": canonical_ref,
                        "loaded_skills": state.loaded_skills,
                        "instructions": ref_text,
                    }
                    if pinned_now:
                        ref_res["pinned_for_current_stage"] = True
                    return ref_res
                skill_text = self.prompts.load_skill_prompt(skill_name)
                refs = self.prompts.list_skill_references(skill_name)
                sources = list(self.prompts.get_source_skills(skill_name))
            except (ValueError, FileNotFoundError) as exc:
                return {"ok": False, "error": str(exc)}
            state.mark_skill_loaded(skill_name)
            pinned_now = False
            if (
                skill_name not in PRIMARY_SCENARIOS
                and skill_name not in STAGE_ACTIVE_SPECIALIST_SKILLS.get(state.stage, frozenset())
            ):
                state.pinned_skill = skill_name
                pinned_now = True
            self.store.save_state(state)
            load_res: dict[str, Any] = {
                "ok": True,
                "skill_name": skill_name,
                "source_skills": sources,
                "loaded_skills": state.loaded_skills,
                "instructions": skill_text,
                "available_references": refs,
                "reference_hint": (
                    "以上为完整无精简的主技能规范。凡主规范中指明需要按需读取的参考文档、风格手册、决策矩阵、算法 Cookbook、代码模板或审校清单，"
                    "请调用 `load_skill(skill_name=\""
                    + str(skill_name)
                    + "\", reference=\"<available_references中的相对路径>\")` 完整读取原文并严格执行，严禁凭印象精简或跳过。"
                ),
            }
            if pinned_now:
                load_res["pinned_for_current_stage"] = True
            return load_res

        if name == "update_session_state":
            try:
                state.apply_patch(args)
            except Exception as exc:
                return {"ok": False, "error": f"状态更新参数校验失败：{exc}"}
            self.store.save_state(state)
            active_skills, folded_skills = self.prompts.resolve_stage_skills(state)
            res_payload: dict[str, Any] = {
                "ok": True,
                "stage": state.stage,
                "summary": {
                    "discipline": state.project_meta.discipline,
                    "discipline_confirmed": state.project_meta.discipline_confirmed,
                    "title": state.project_meta.title,
                    "has_brief": state.assignment_brief is not None,
                    "rubric_count": len(state.rubric_items),
                    "rubric_covered": sum(1 for r in state.rubric_items if r.covered),
                    "outline_count": len(state.outline_sections),
                    "symbol_count": len(state.symbol_table),
                    "terminology_count": len(state.terminology_ledger),
                    "figure_table_count": len(state.figure_table_registry),
                    "open_placeholders": sum(1 for p in state.placeholders if not p.resolved),
                    "audit_gates_passed": sum(1 for g in state.audit_gates if g.status == "passed"),
                    "saved_draft_sections": len(state.draft_sections),
                    "open_review_issues": sum(1 for i in state.review_issues if i.status == "open"),
                    "active_skills": active_skills,
                    "folded_skills": folded_skills,
                    "profiled_datasets_count": len(state.profiled_datasets),
                },
            }
            reminders: list[str] = []
            stage_warnings: list[str] = []

            if state.stage in ("outline_review", "drafting", "auditing") and not state.project_meta.discipline_confirmed:
                stage_warnings.append(
                    f"阶段护栏提醒：当前已推进至 `{state.stage}` 阶段，但尚未与学生确认课程所属学科大类（`discipline_confirmed=False`），"
                    "请尽快确认以锁定学科写作与审校基准。"
                )

            if state.stage == "drafting" and not state.outline_sections and state.scenario != "polish_and_defense":
                stage_warnings.append(
                    "阶段护栏提醒：当前已进入正文撰写阶段（`drafting`），但全局账本尚未登记章节大纲（`outline_sections` 为空），"
                    "建议先与学生确认并写入章节大纲再分章展开。"
                )

            if (
                (state.stage == "auditing" or bool(args.get("audit_gates")))
                and "rubric_peer_review" not in state.loaded_skills
            ):
                msg = (
                    "检测到已进入终审阶段或正在更新 audit_gates，但尚未加载 `rubric_peer_review` 专项审校规范。"
                    "请先调用 `load_skill(skill_name=\"rubric_peer_review\")`，严格按三视角盲审与 12 轴法医一致性清单复核后再定稿。"
                )
                stage_warnings.append(msg)
                reminders.append(msg)

            missing_ptr = [
                r.rubric_id or r.criterion[:14]
                for r in state.rubric_items
                if r.covered and not r.evidence_pointer.strip()
            ]
            if missing_ptr and isinstance(args.get("rubric_items"), list):
                reminders.append(
                    f"采分点 {', '.join(missing_ptr[:4])} 已标记为已覆盖（covered），但尚未填写 `evidence_pointer`（正文章节/图表具体位置），请补充证据定位以便终审溯源。"
                )

            if state.stage in ("outline_review", "drafting") and state.rubric_items and state.outline_sections:
                unmapped = [
                    f"{r.rubric_id}({r.criterion[:14]})"
                    for r in state.rubric_items
                    if not r.mapped_sections and not r.covered
                ]
                if unmapped:
                    reminders.append(
                        f"当前仍有采分点未关联到大纲承接章节：{', '.join(unmapped[:4])}，建议在 `outline_sections[].rubric_ids` 或 `rubric_items[].mapped_sections` 中补齐映射。"
                    )

            if state.stage in ("auditing", "delivered"):
                uncovered_rids = [r.rubric_id or r.criterion[:14] for r in state.rubric_items if not r.covered]
                if uncovered_rids:
                    stage_warnings.append(
                        f"阶段护栏提醒：当前处于 `{state.stage}` 阶段，仍有未覆盖评分点：{', '.join(uncovered_rids[:5])}。"
                    )
                open_ph = [p.placeholder_id for p in state.placeholders if not p.resolved]
                if open_ph:
                    stage_warnings.append(
                        f"阶段护栏提醒：当前仍有 {len(open_ph)} 项待补占位符未消解（{', '.join(open_ph[:4])}）。"
                    )

            if state.stage == "delivered":
                passed_gates = {g.gate_id for g in state.audit_gates if g.status == "passed"}
                if len(passed_gates) < 4:
                    stage_warnings.append(
                        f"阶段护栏提醒：已标记为交付阶段（`delivered`），但四道终审质量门禁（`audit_gates`）仅通过 "
                        f"{len(passed_gates)}/4 项，请完成全部四道门禁复核后再正式交稿。"
                    )
                open_critical = [
                    i.issue_id for i in state.review_issues if i.status == "open" and i.severity == "critical"
                ]
                if open_critical:
                    stage_warnings.append(
                        f"阶段护栏提醒：当前仍有 {len(open_critical)} 项关键审校建议未处理（{', '.join(open_critical[:4])}），"
                        "建议先修改或确认处理后再正式定稿交付。"
                    )

            if stage_warnings:
                res_payload["stage_warnings"] = stage_warnings
            if reminders:
                res_payload["reminder"] = " ".join(reminders)
            return res_payload

        if name == "parse_assignment_brief":
            res = await parse_assignment_brief(
                file_paths=args.get("file_paths"),
                raw_text=str(args.get("raw_text") or ""),
                allowed_roots=self._allowed_read_roots(state.session_id),
                settings=self.settings,
            )
            if res.get("ok") and bool(args.get("apply_to_state", True)):
                apply_parsed_brief_to_state(state, res, overwrite_meta=False)
                self.store.save_state(state)
                res["applied_to_state"] = True
                res["rubric_items"] = [r.model_dump() for r in state.rubric_items]
            return res

        if name == "file_parser":
            return await asyncio.to_thread(
                parse_file,
                file_path=str(args.get("file_path", "")),
                allowed_roots=self._allowed_read_roots(state.session_id),
                mode=str(args.get("mode", "outline")),
                start_page=args.get("start_page"),
                end_page=args.get("end_page"),
            )

        if name == "academic_search":
            res = await search_academic_literature(
                query=str(args.get("query", "")),
                sources=args.get("sources"),
                year_from=args.get("year_from"),
                year_to=args.get("year_to"),
                limit=int(args.get("limit", 8)),
                verify_doi=args.get("verify_doi"),
                citation_style=state.project_meta.citation_style,
                contact_email=self.settings.academic_contact_email,
            )
            if res.get("ok"):
                for item in res.get("results") or []:
                    ref = state.add_reference(
                        formatted_citation=item.get("formatted_citation", ""),
                        title=item.get("title", ""),
                        authors=item.get("authors") or [],
                        year=item.get("year"),
                        doi=item.get("doi") or "",
                        source="academic_search",
                    )
                    item["ref_index"] = ref.ref_index
                self.store.save_state(state)
            return res

        if name == "textbook_search":
            res = await search_online_textbooks(
                title=str(args.get("title", "")),
                publisher=str(args.get("publisher") or ""),
                author=str(args.get("author") or ""),
                limit=int(args.get("limit", 6)),
                citation_style=state.project_meta.citation_style,
                contact_email=self.settings.academic_contact_email,
                web_search_provider=self.settings.web_search_provider,
                web_search_api_key=self.settings.web_search_api_key,
            )
            if res.get("ok") and bool(args.get("save_top_match", True)):
                results_list = res.get("results") or []
                if results_list:
                    top_book = results_list[0]
                    imported = await import_textbook_to_session(
                        book=top_book,
                        session_upload_dir=self.settings.uploads_dir / state.session_id,
                        citation_style=state.project_meta.citation_style,
                    )
                    ref = state.add_reference(
                        formatted_citation=imported.get("formatted_citation", ""),
                        title=imported.get("title", ""),
                        authors=imported.get("authors") or [],
                        year=imported.get("year"),
                        doi=imported.get("doi") or "",
                        source="academic_search",
                        verification_note="在线书目与电子书库检索核验教材",
                    )
                    top_book["ref_index"] = ref.ref_index
                    res["imported_textbook"] = {
                        **imported,
                        "ref_index": ref.ref_index,
                    }
                    self.store.save_state(state)
            return res

        if name == "verify_references":
            style = args.get("citation_style") or state.project_meta.citation_style
            res = await verify_references_batch(
                references=args.get("references") or [],
                citation_style=style,
                contact_email=self.settings.academic_contact_email,
            )
            if res.get("ok"):
                for item in res.get("results") or []:
                    auth = item.get("authoritative") or {}
                    claimed = item.get("claimed") or {}
                    issues = [i.get("message", "") for i in (item.get("critical_issues") or []) + (item.get("warning_issues") or [])]
                    state.add_reference(
                        formatted_citation=item.get("corrected_citation") or claimed.get("raw_citation") or "",
                        title=auth.get("title") or claimed.get("title") or "",
                        authors=auth.get("authors") or claimed.get("authors") or [],
                        year=auth.get("year") or claimed.get("year"),
                        doi=auth.get("doi") or claimed.get("doi") or "",
                        source="academic_search" if auth else "user_upload",
                        verification_status=item.get("status", "unverifiable"),
                        verification_note="；".join(issues[:2]),
                    )
                self.store.save_state(state)
            return res

        if name == "profile_dataset":
            file_path_arg = str(args.get("file_path", ""))
            res = await asyncio.to_thread(
                profile_dataset,
                file_path=file_path_arg,
                allowed_roots=self._allowed_read_roots(state.session_id),
                group_by=args.get("group_by"),
                sheet_name=args.get("sheet_name"),
            )
            if res.get("ok"):
                state.mark_dataset_profiled(file_path_arg)
                self.store.save_state(state)
                res["profiled_datasets"] = list(state.profiled_datasets)
            return res

        if name == "web_search":
            return await search_web(
                query=str(args.get("query", "")),
                provider=self.settings.web_search_provider,
                api_key=self.settings.web_search_api_key,
                category=str(args.get("category", "general")),
                max_results=int(args.get("max_results", 5)),
            )

        if name == "python_sandbox":
            purpose = str(args.get("purpose", "statistics"))
            input_files_arg = args.get("input_files")
            res = await asyncio.to_thread(
                run_python_sandbox,
                code=str(args.get("code", "")),
                purpose=purpose,
                sandbox_root=self.settings.sandbox_dir,
                session_id=state.session_id,
                input_files=input_files_arg,
                allowed_input_roots=self._allowed_read_roots(state.session_id),
                timeout_sec=int(args.get("timeout_sec", 20)),
                backend=self.settings.sandbox_backend,
                docker_image=self.settings.sandbox_docker_image,
            )
            if purpose == "plotting":
                unprofiled = self._find_unprofiled_tabular_files(state, input_files_arg)
                if unprofiled:
                    res["stage_warnings"] = [
                        f"阶段护栏提醒：检测到会话包含尚未剖析的表格数据文件（{', '.join(unprofiled[:4])}），"
                        "在调用 python_sandbox(purpose='plotting') 绘制定量图前应先调用 profile_dataset 检查样本量与分布"
                        "（严禁 n<10 画均值柱、双 Y 轴或饼图）。"
                    ]
            return res

        if name == "save_section_draft":
            section_id_arg = str(args.get("section_id") or "").strip()
            title_arg = str(args.get("title") or "").strip()
            content_arg = str(args.get("content_md") or "")
            status_arg = str(args.get("status") or "drafted").strip()
            if status_arg not in ("drafting", "drafted", "revised", "approved"):
                status_arg = "drafted"
            if not section_id_arg or not content_arg.strip():
                return {"ok": False, "error": "save_section_draft 需要非空的 section_id 与 content_md。"}
            # Ensure latest in-memory state mutations are flushed before store updates draft index
            self.store.save_state(state)
            saved = self.store.save_section_draft(
                state.session_id,
                section_id=section_id_arg,
                title=title_arg,
                content_md=content_arg,
                status=status_arg,  # type: ignore[arg-type]
                change_note=str(args.get("change_note") or ""),
                summary=str(args.get("summary") or ""),
                rubric_ids=[str(r) for r in (args.get("rubric_ids") or []) if str(r).strip()],
                resolved_issue_ids=[str(i) for i in (args.get("resolved_issue_ids") or []) if str(i).strip()],
            )
            fresh = self.store.load_state(state.session_id)
            if fresh is not None:
                for field_name in type(state).model_fields:
                    setattr(state, field_name, getattr(fresh, field_name))
                if saved.get("resolved_issue_ids"):
                    sync_audit_gates_from_issues(state)
                    self.store.save_state(state)
                    uid = self.store.get_session_user_id(state.session_id)
                    resolved_set = set(saved.get("resolved_issue_ids") or [])
                    for iss in state.review_issues:
                        if iss.issue_id in resolved_set and iss.status in ("accepted", "user_edited"):
                            self.profiles.record_memory_from_review_decision(uid, state, iss)
            return {
                "ok": True,
                **saved,
                "total_saved_sections": len(state.draft_sections),
                "total_saved_words": sum(d.word_count for d in state.draft_sections),
            }

        if name == "read_section_draft":
            sec_id = str(args.get("section_id") or "").strip()
            if not sec_id:
                return {"ok": False, "error": "section_id 不能为空（读取全篇索引请传 '*'）。"}
            if sec_id == "*":
                if bool(args.get("assemble_full", False)):
                    assembled = self.store.assemble_full_draft_markdown(state.session_id)
                    return {"ok": True, **assembled}
                drafts = self.store.list_latest_section_drafts(state.session_id)
                return {
                    "ok": True,
                    "section_count": len(drafts),
                    "total_word_count": sum(int(d.get("word_count") or 0) for d in drafts),
                    "sections": [
                        {
                            "section_id": d["section_id"],
                            "title": d["title"],
                            "version": d["version"],
                            "word_count": d["word_count"],
                            "status": d["status"],
                            "change_note": d["change_note"],
                            "updated_at": d["created_at"],
                        }
                        for d in drafts
                    ],
                }
            ver_arg = args.get("version")
            draft = self.store.get_section_draft(
                state.session_id,
                sec_id,
                version=int(ver_arg) if ver_arg is not None else None,
            )
            if draft is None:
                return {
                    "ok": False,
                    "error": f"未找到章节 `{sec_id}`{f' 版本 v{ver_arg}' if ver_arg else ''} 的已保存草稿。",
                }
            versions = self.store.list_section_draft_versions(state.session_id, sec_id)
            return {
                "ok": True,
                "draft": draft,
                "available_versions": [
                    {
                        "version": v["version"],
                        "word_count": v["word_count"],
                        "status": v["status"],
                        "change_note": v["change_note"],
                        "created_at": v["created_at"],
                    }
                    for v in versions
                ],
            }

        if name == "run_independent_review":
            self.store.save_state(state)
            res = await run_isolated_review(
                state=state,
                store=self.store,
                prompts=self.prompts,
                settings=self.settings,
                source_markdown=str(args.get("source_markdown") or ""),
                section_id=str(args.get("section_id") or ""),
                submitted_issues=args.get("issues") if isinstance(args.get("issues"), list) else None,
                replace_open=bool(args.get("replace_open", True)),
            )
            return res

        if name == "resolve_review_issue":
            iid = str(args.get("issue_id") or "").strip()
            new_status = str(args.get("status") or "accepted").strip()
            if new_status not in ("accepted", "user_edited", "dismissed", "open"):
                new_status = "accepted"
            updated = state.resolve_review_issue(
                iid,
                status=new_status,  # type: ignore[arg-type]
                decision_note=str(args.get("decision_note") or ""),
            )
            if updated is None:
                return {"ok": False, "error": f"未找到审校建议编号 `{iid}`。"}
            sync_audit_gates_from_issues(state)
            self.store.save_state(state)
            recorded_mem = None
            if updated.status in ("accepted", "user_edited"):
                uid = self.store.get_session_user_id(state.session_id)
                recorded_mem = self.profiles.record_memory_from_review_decision(uid, state, updated)
            res_resolve: dict[str, Any] = {
                "ok": True,
                "issue": updated.model_dump(),
                "remaining_open": sum(1 for i in state.review_issues if i.status == "open"),
            }
            if recorded_mem is not None:
                res_resolve["recorded_memory_id"] = recorded_mem["memory_id"]
            return res_resolve

        if name == "document_exporter":
            blocked = self._check_early_export_gate(state, args)
            if blocked is not None:
                return blocked
            res = await asyncio.to_thread(
                export_document,
                source_markdown=str(args.get("source_markdown", "")),
                target_format=str(args.get("target_format", "docx")),
                output_path=str(args.get("output_path", "output.docx")),
                exports_dir=self.settings.exports_dir / state.session_id,
                allowed_roots=self._allowed_read_roots(state.session_id),
                template_path=args.get("template_path"),
                citation_style=str(args.get("citation_style", state.project_meta.citation_style)),
                overwrite_confirmed=bool(args.get("overwrite_confirmed", False)),
                state=state,
                use_saved_drafts=bool(args.get("use_saved_drafts", False)),
                store=self.store,
            )
            export_stage_warnings: list[str] = []
            if state.stage not in ("auditing", "delivered"):
                export_stage_warnings.append(
                    f"阶段护栏提醒：当前处于 `{state.stage}` 阶段（尚未完成 `auditing` 四道质量门禁终审），本次导出建议仅作为阶段草稿预览。"
                )
            elif "rubric_peer_review" not in state.loaded_skills:
                export_stage_warnings.append(
                    "阶段护栏提醒：正式终审导出前建议先调用 `load_skill(skill_name='rubric_peer_review')` 完成 12 轴一致性复核。"
                )
            if export_stage_warnings:
                res["stage_warnings"] = export_stage_warnings
            return res

        if name == "export_defense_pptx":
            blocked = self._check_early_export_gate(state, args)
            if blocked is not None:
                return blocked
            res = await asyncio.to_thread(
                export_defense_pptx,
                deck_title=str(args.get("deck_title") or state.project_meta.title or "本科课程答辩汇报"),
                slides=args.get("slides") or [],
                output_path=str(args.get("output_path", "defense_slides.pptx")),
                exports_dir=self.settings.exports_dir / state.session_id,
                allowed_roots=self._allowed_read_roots(state.session_id),
                subtitle=str(args.get("subtitle") or state.project_meta.course_name or ""),
                overwrite_confirmed=bool(args.get("overwrite_confirmed", False)),
            )
            pptx_warnings: list[str] = []
            if state.stage not in ("auditing", "delivered") and state.scenario != "polish_and_defense":
                pptx_warnings.append(
                    f"阶段护栏提醒：当前处于 `{state.stage}` 阶段，主报告尚未完成终审定稿，答辩 PPT 数据请在终审后二次核对。"
                )
            open_ph = sum(1 for p in state.placeholders if not p.resolved)
            if open_ph > 0:
                pptx_warnings.append(f"阶段护栏提醒：当前会话仍有 {open_ph} 项待补占位符未消解，请确认答辩幻灯片未引用待补数值。")
            if pptx_warnings:
                res["stage_warnings"] = pptx_warnings
            return res

        return {"ok": False, "error": f"未知工具：{name}"}
