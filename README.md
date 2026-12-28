<p align="center">
  <img src="./github-mcp.png" alt="GitHub MCP Server v3 Banner" width="100%">
</p>



# GitHub MCP Server v3

A production-ready **Remote MCP (Model Context Protocol) Server** for GitHub with full **OAuth 2.1 + PKCE** authentication.

This server allows **Claude Web** and **Claude Desktop** to securely access GitHub repositories using **each user's own GitHub account**—no shared Personal Access Token required.

<p>
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/MCP-Streamable%20HTTP-6E40C9" alt="MCP Streamable HTTP">
  <img src="https://img.shields.io/badge/OAuth%202.1-PKCE%20S256-0A7E3A" alt="OAuth 2.1 PKCE">
  <img src="https://img.shields.io/badge/License-MIT-blue" alt="MIT License">
   <img src="https://github.com/nitesh-kumar-pandey/github-mcp-server/actions/workflows/ci.yml/badge.svg?branch=master" alt="CI Status">

</p>


---

## Features

- Remote MCP (**Streamable HTTP Transport**)
- **27 GitHub MCP Tools** (repos, branches, files, issues, PRs, releases, workflows, orgs & search)
- GitHub OAuth Authentication (per-user isolation)
- OAuth 2.1 Authorization Code Flow with **PKCE (`S256`)**
- Dynamic Client Registration (`/register`) & OAuth Discovery Endpoints
- Bearer Token, JWT Browser Sessions & Personal API Key support
- Encrypted GitHub Token Storage
- **SQLite** (Development) & **PostgreSQL** (Production)
- **Claude Web** & **Claude Desktop** compatible

---

## Architecture & OAuth Flow

```mermaid
sequenceDiagram
    participant C as Claude / MCP Client
    participant S as FastMCP + FastAPI Server
    participant DB as PostgreSQL / SQLite
    participant GH as GitHub API

    C->>S: 1. Connect to /mcp
    S-->>C: 2. 401 Unauthorized (OAuth Metadata)
    C->>S: 3. POST /register (Dynamic Client)
    C->>S: 4. GET /authorize (PKCE code_challenge)
    S->>DB: Store auth state & PKCE challenge
    S-->>C: 5. Redirect to GitHub OAuth login
    C->>S: 6. POST /token (code + code_verifier)
    S->>DB: Verify PKCE & store encrypted GitHub token
    S-->>C: 7. Return Bearer access token
    C->>S: 8. MCP Tool Call (with Bearer token)
    S->>GH: 9. Execute GitHub API request
    GH-->>S: 10. Return GitHub data
    S-->>C: 11. Return structured MCP response
```

Each user authenticates with **their own GitHub account**. Your repositories remain private, and the server stores each user's encrypted GitHub access token separately.

---

## Connect to Clients

The live remote server is hosted on Render at:

```text
https://github-mcp-server-2.onrender.com/mcp
```

> **Note:** Render free-tier instances spin down when idle, so the first request after inactivity typically takes ~30–50 seconds to wake up.

### Claude Web (Custom Connector)
1. Go to **Plugins** → click **Add** → select **Add custom connector**.
2. Enter the Server URL: `https://github-mcp-server-2.onrender.com/mcp`
3. Set Sign-in method to **Detect when connecting** (or **OAuth**) and click **Add**.
4. When prompted, complete the **GitHub OAuth 2.1 + PKCE** login flow in your browser.
5. Sign in with **your own GitHub account** and approve access.

### Claude Desktop
Add the following to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "github-mcp-v3": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://github-mcp-server-2.onrender.com/mcp"
      ]
    }
  }
}
```

Restart Claude Desktop and complete the browser authentication prompt when connecting for the first time.

> **Note on OAuth Client ID:** Because the server supports **Dynamic Client Registration** (`/register`), Claude registers automatically during setup.

---

## API & Endpoints

Interactive OpenAPI documentation is available locally at `http://localhost:8000/docs` when running the server.

| Endpoint | Method | Purpose | Auth Required |
|---|---|---|---|
| `/health` | `GET` | Service health check | No |
| `/mcp-info` | `GET` | MCP server metadata and capabilities | No |
| `/mcp` | `POST` / `GET` | Streamable HTTP MCP endpoint | Yes (Bearer token) |
| `/register` | `POST` | Dynamic OAuth client registration | No |
| `/authorize` | `GET` / `POST` | OAuth 2.1 + PKCE authorization endpoint | User login |
| `/token` | `POST` | Exchange auth code / refresh token for access token | Client + PKCE |
| `/tools` | `GET` | List available GitHub MCP tools | Yes (Bearer token) |
| `/.well-known/oauth-protected-resource` | `GET` | OAuth protected resource metadata | No |
| `/.well-known/oauth-authorization-server` | `GET` | OAuth authorization server metadata | No |

---

## Available MCP Tools (27)

| Category | Tool Name | Purpose |
|---|---|---|
| **Identity & Search** | `whoami` | Get the authenticated user's GitHub profile details |
| | `search_repositories` | Search GitHub repositories |
| | `search_code` | Search code across GitHub repositories |
| **Repositories** | `list_my_repositories` | List repositories for the authenticated user |
| | `get_repository` | Fetch metadata and details for a repository |
| | `create_repository` | Create a new GitHub repository |
| | `delete_repository` | Delete a repository |
| **Branches & Commits** | `list_branches` | List branches in a repository |
| | `create_branch` | Create a new branch |
| | `list_commits` | List commits in a repository |
| **Files & Folders** | `read_file` | Read file contents from a repository |
| | `upload_file` | Create or update a file in a repository |
| | `delete_file` | Delete a file from a repository |
| | `push_folder` | Push a local folder of files to a repository |
| **Issues & Discussions** | `list_issues` | List issues in a repository |
| | `create_issue` | Create a new issue |
| | `close_issue` | Close an existing issue |
| | `list_discussions` | List discussions in a repository |
| **Pull Requests & Releases** | `list_pull_requests` | List pull requests in a repository |
| | `create_pull_request` | Create a new pull request |
| | `list_releases` | List releases in a repository |
| | `create_release` | Create a new release |
| **GitHub Actions** | `list_workflows` | List GitHub Actions workflows |
| | `run_workflow` | Trigger a workflow dispatch run |
| | `workflow_status` | Check the status of a workflow run |
| **Organizations** | `list_org_repos` | List repositories in an organization |
| | `list_org_members` | List members of an organization |

---

## Example Prompts

- `"Who am I signed in as on GitHub?"`
- `"List my GitHub repositories."`
- `"Show details for my repository my-project."`
- `"List open issues in my-project."`
- `"Create a GitHub issue titled 'Bug Report' in my-project."`
- `"Show pull requests in my-project."`
- `"Create a branch named feature/login."`
- `"Check the latest workflow status for my-project."`

---

## Local Installation & Setup

### Requirements
- Python 3.11+
- SQLite (Development) or PostgreSQL (Production)

### 1. Clone and install

```bash
git clone https://github.com/nitesh-kumar-pandey/github-mcp-server.git
cd github-mcp-server

python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Environment variables
Create a `.env` file in the root directory:

```env
APP_ENV=development
DATABASE_URL=sqlite:///./github_mcp.db

GITHUB_CLIENT_ID=YOUR_GITHUB_CLIENT_ID
GITHUB_CLIENT_SECRET=YOUR_GITHUB_CLIENT_SECRET
OAUTH_REDIRECT_URI=http://localhost:8000/auth/callback

JWT_SECRET_KEY=CHANGE_ME
ENCRYPTION_KEY=CHANGE_ME
AGENTFORCE_NO_AUTH=False
MCP_API_KEY=
APP_PORT=8000
```

For production on PostgreSQL, set `APP_ENV=production`, `AGENTFORCE_NO_AUTH=False`, and `DATABASE_URL=postgresql://...`.

### 3. Run the server

```bash
python -m app.main
```

or

```bash
uvicorn app.main:api --reload
```

---

## Security

- OAuth 2.1 with PKCE (`S256`)
- Encrypted per-user GitHub access tokens
- Single-use authorization codes & expiring access tokens
- JWT browser sessions & optional personal API keys
- HTTPS-only production cookies
- Users can only access repositories their GitHub account already has permission to view

### Key Rotation (`ENCRYPTION_KEY`)
GitHub access tokens are encrypted at rest using `ENCRYPTION_KEY`. If you rotate it in production, previously stored tokens will no longer decrypt—users will need to re-authenticate via GitHub OAuth (or run a migration script to re-encrypt them).

---

## Deployment

Recommended platforms: **Render**, **Railway**, **Fly.io**, **Azure**, **AWS**.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/nitesh-kumar-pandey/github-mcp-server)


---
## Contributing

Contributions are welcome! Please see [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, testing (`python -m pytest tests/test_smoke.py -v`), and PR guidelines.

For AI coding agents working on this repository, see [AGENTS.md](AGENTS.md).

---

## License

This project is licensed under the [MIT License](LICENSE).

---

## Author

Developed by **Nitesh Kumar Pandey**
- GitHub: [https://github.com/nitesh-kumar-pandey](https://github.com/nitesh-kumar-pandey)
- Portfolio: [https://niteshpandey.vercel.app](https://niteshpandey.vercel.app)
