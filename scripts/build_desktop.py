"""Build the Course Paper Writer standalone desktop application locally."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(cmd: list[str], cwd: Path) -> None:
    print(f">>> {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(cwd), check=True)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = argparse.ArgumentParser(description="Build Course Paper Writer desktop bundle.")
    parser.add_argument("--skip-frontend", action="store_true", help="Reuse existing frontend/dist.")
    parser.add_argument("--installer", action="store_true", help="Also build Windows Inno Setup installer if iscc exists.")
    parser.add_argument("--version", default="0.4.10", help="Release version string for installer filename.")
    args = parser.parse_args()

    if not args.skip_frontend:
        npm_bin = shutil.which("npm") or shutil.which("npm.cmd")
        if not npm_bin:
            raise SystemExit("npm not found. Please install Node.js 20+ first.")
        _run([npm_bin, "run", "build"], cwd=ROOT / "frontend")

    # Generate app icons (.png & .ico)
    _run([sys.executable, str(ROOT / "packaging" / "generate_icon.py")], cwd=ROOT)

    # Run PyInstaller
    _run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--clean",
            "--noconfirm",
            str(ROOT / "packaging" / "course_paper_writer.spec"),
        ],
        cwd=ROOT,
    )

    out_dir = ROOT / "dist" / "CoursePaperWriter"
    print(f"\nBuild complete: {out_dir}")

    if args.installer and sys.platform == "win32":
        iscc = shutil.which("iscc") or shutil.which("ISCC")
        if not iscc:
            local_app_data = Path.home() / "AppData" / "Local"
            for cand in (
                local_app_data / "Programs" / "Inno Setup 6" / "ISCC.exe",
                Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
                Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
            ):
                if cand.is_file():
                    iscc = str(cand)
                    break
        if not iscc:
            raise SystemExit(
                "Inno Setup (ISCC.exe) not found, cannot build Windows .exe installer."
            )
        _run([iscc, f"/DAppVersion={args.version}", str(ROOT / "packaging" / "installer.iss")], cwd=ROOT)
        print(f"Windows installer created in: {ROOT / 'dist' / 'installer'}")


if __name__ == "__main__":
    main()
