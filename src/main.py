"""Run the same explicit CLI as the installed tradingagents command."""


def main():
    from pathlib import Path

    from dotenv import load_dotenv

    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env", override=False)
    load_dotenv(root / ".env.enterprise", override=False)

    from cli.main import app

    app()


if __name__ == "__main__":
    main()
