"""Tool registry: loads schemas/tools.json and dispatches all agent tools."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from course_paper_writer.config import Settings
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import SessionState, SQLiteSessionStore
from course_paper_writer.tools.academic_search import search_academic_literature
from course_paper_writer.tools.data_profiler import profile_dataset
from course_paper_writer.tools.exporter import export_document
from course_paper_writer.tools.file_parser import parse_file
from course_paper_writer.tools.pptx_exporter import export_defense_pptx
from course_paper_writer.tools.python_sandbox import run_python_sandbox
from course_paper_writer.tools.ref_verifier import verify_references_batch
from course_paper_writer.tools.textbook_search import import_textbook_to_session, search_online_textbooks
from course_paper_writer.tools.web_search import search_web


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
                    if skill_name not in state.loaded_skills:
                        state.mark_skill_loaded(skill_name)
                        self.store.save_state(state)
                    return {
                        "ok": True,
                        "skill_name": skill_name,
                        "reference": canonical_ref,
                        "loaded_skills": state.loaded_skills,
                        "instructions": ref_text,
                    }
                skill_text = self.prompts.load_skill_prompt(skill_name)
                refs = self.prompts.list_skill_references(skill_name)
                sources = list(self.prompts.get_source_skills(skill_name))
            except (ValueError, FileNotFoundError) as exc:
                return {"ok": False, "error": str(exc)}
            state.mark_skill_loaded(skill_name)
            self.store.save_state(state)
            return {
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

        if name == "update_session_state":
            try:
                state.apply_patch(args)
            except Exception as exc:
                return {"ok": False, "error": f"状态更新参数校验失败：{exc}"}
            self.store.save_state(state)
            res_payload: dict[str, Any] = {
                "ok": True,
                "stage": state.stage,
                "summary": {
                    "discipline": state.project_meta.discipline,
                    "discipline_confirmed": state.project_meta.discipline_confirmed,
                    "title": state.project_meta.title,
                    "outline_count": len(state.outline_sections),
                    "symbol_count": len(state.symbol_table),
                    "terminology_count": len(state.terminology_ledger),
                    "figure_table_count": len(state.figure_table_registry),
                    "open_placeholders": sum(1 for p in state.placeholders if not p.resolved),
                    "audit_gates_passed": sum(1 for g in state.audit_gates if g.status == "passed"),
                },
            }
            if (
                (state.stage == "auditing" or bool(args.get("audit_gates")))
                and "rubric_peer_review" not in state.loaded_skills
            ):
                res_payload["reminder"] = (
                    "检测到已进入终审阶段或正在更新 audit_gates，但尚未加载 `rubric_peer_review` 专项审校规范。"
                    "请先调用 `load_skill(skill_name=\"rubric_peer_review\")`，严格按三视角盲审与 12 轴法医一致性清单复核后再定稿。"
                )
            return res_payload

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
            return await asyncio.to_thread(
                profile_dataset,
                file_path=str(args.get("file_path", "")),
                allowed_roots=self._allowed_read_roots(state.session_id),
                group_by=args.get("group_by"),
                sheet_name=args.get("sheet_name"),
            )

        if name == "web_search":
            return await search_web(
                query=str(args.get("query", "")),
                provider=self.settings.web_search_provider,
                api_key=self.settings.web_search_api_key,
                category=str(args.get("category", "general")),
                max_results=int(args.get("max_results", 5)),
            )

        if name == "python_sandbox":
            return await asyncio.to_thread(
                run_python_sandbox,
                code=str(args.get("code", "")),
                purpose=str(args.get("purpose", "statistics")),
                sandbox_root=self.settings.sandbox_dir,
                session_id=state.session_id,
                input_files=args.get("input_files"),
                allowed_input_roots=self._allowed_read_roots(state.session_id),
                timeout_sec=int(args.get("timeout_sec", 20)),
                backend=self.settings.sandbox_backend,
                docker_image=self.settings.sandbox_docker_image,
            )

        if name == "document_exporter":
            return await asyncio.to_thread(
                export_document,
                source_markdown=str(args.get("source_markdown", "")),
                target_format=str(args.get("target_format", "docx")),
                output_path=str(args.get("output_path", "output.docx")),
                exports_dir=self.settings.exports_dir / state.session_id,
                allowed_roots=self._allowed_read_roots(state.session_id),
                template_path=args.get("template_path"),
                citation_style=str(args.get("citation_style", state.project_meta.citation_style)),
                overwrite_confirmed=bool(args.get("overwrite_confirmed", False)),
            )

        if name == "export_defense_pptx":
            return await asyncio.to_thread(
                export_defense_pptx,
                deck_title=str(args.get("deck_title") or state.project_meta.title or "本科课程答辩汇报"),
                slides=args.get("slides") or [],
                output_path=str(args.get("output_path", "defense_slides.pptx")),
                exports_dir=self.settings.exports_dir / state.session_id,
                allowed_roots=self._allowed_read_roots(state.session_id),
                subtitle=str(args.get("subtitle") or state.project_meta.course_name or ""),
                overwrite_confirmed=bool(args.get("overwrite_confirmed", False)),
            )

        return {"ok": False, "error": f"未知工具：{name}"}
