import sys
from pathlib import Path

from passport_engine.cli import main

if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        project = Path(__file__).resolve().parent
        data = project / "data"
        args = ["--centres", str(data / "centres.csv"), "--apps", str(data / "applications.csv"),
                "--docs", str(data / "documents.csv"), "--events", str(data / "events.csv"),
                "--out", str(project / "out")]
        if not all((data / name).is_file() for name in ("centres.csv", "applications.csv", "documents.csv", "events.csv")):
            sys.exit(f'Sample inputs are missing. Run: python "{project / "tools" / "generate_sample_data.py"}"')
    sys.exit(main(args))
