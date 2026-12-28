# Contributing to GitHub MCP Server v3

Thank you for your interest in contributing! Whether it's a bug fix, a new GitHub MCP tool, or documentation improvements, contributions are welcome.

## Local Setup

1. **Fork & clone** the repository:
   ```bash
   git clone [https://github.com/](https://github.com/)<your-username>/github-mcp-server.git
   cd github-mcp-server
   ```

2. **Create a virtual environment & install dependencies:**
   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # Linux/macOS
   source .venv/bin/activate

   pip install -r requirements.txt
   pip install pytest httpx
   ```

3. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in your local values (SQLite works out of the box for development).

4. **Run the server locally:**
   ```bash
   python -m app.main
   ```

## Running Tests

Before opening a pull request, make sure the smoke tests pass:

```bash
python -m pytest tests/test_smoke.py -v
```

## Pull Request Guidelines

- Create a new branch from `master` (e.g. `feat/add-new-tool` or `fix/oauth-callback`).
- Keep changes focused and small.
- Never commit `.env`, API keys, tokens, or local SQLite database files.
- If you add a new MCP tool, update the **Available MCP Tools** table in `README.md`.
- Ensure GitHub Actions CI passes on your pull request.

## Reporting Security Issues

If you discover a security vulnerability, please do not open a public issue. Contact the maintainer directly via GitHub.
