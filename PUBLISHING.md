# Publishing ovito-mcp

How MCP distribution works: **PyPI hosts the actual package**; the MCP registries are *metadata-only*
and point at it. So publish to PyPI first, then register the metadata, then let the directories index it.

Prereqs (one-time): a [PyPI](https://pypi.org) account, the GitHub repo public at
`github.com/wjgoarxiv/ovito-mcp`, and a [GitHub](https://github.com) account (for registry auth).
The PyPI name `ovito-mcp` is available (checked). Server name / namespace: **`io.github.wjgoarxiv/ovito-mcp`**.

Already prepared in this repo:
- `pyproject.toml` — packaging + `[project.urls]`; console script `ovito-mcp` → `uvx ovito-mcp`.
- `README.md` — carries the ownership marker `<!-- mcp-name: io.github.wjgoarxiv/ovito-mcp -->`
  (verified present in the built wheel METADATA — PyPI ownership check will pass).
- `server.json` — the official-registry manifest (PyPI, stdio, v0.2.0).
- `.github/workflows/publish.yml` — optional CI that does Steps 1–2 automatically on a GitHub Release.

> Bump the version in **both** `pyproject.toml` and `server.json` for every release; they must match.

---

## Step 1 — PyPI (the package host)  ⭐ required

```bash
uv build                       # -> dist/ovito_mcp-0.2.0-{.tar.gz,.whl}  (already runs clean)
uv publish                     # prompts for a PyPI API token, or use trusted publishing (below)
# or:  python -m twine upload dist/*
```
Verify: <https://pypi.org/project/ovito-mcp/> and `uvx ovito-mcp` (should launch the stdio server).

Recommended: **PyPI Trusted Publishing** (OIDC, no stored token) — add
`github.com/wjgoarxiv/ovito-mcp` as a trusted publisher on PyPI, then the CI in Step 4 uploads with no secrets.

## Step 2 — Official MCP Registry (`registry.modelcontextprotocol.io`)  ⭐ required

The canonical, Anthropic-backed registry. Metadata-only; it verified ownership via the README marker + PyPI.

```bash
# install the publisher CLI (macOS/Linux)
brew install mcp-publisher        # or download the binary from the registry Releases

mcp-publisher login github        # GitHub device-code auth; namespace must be io.github.wjgoarxiv/*
mcp-publisher publish             # validates & publishes ./server.json
# verify:
curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.wjgoarxiv/ovito-mcp"
```
`server.json` is ready; `mcp-publisher init` is only needed if you want to regenerate it.

## Step 3 — Discovery directories (list in all — each has a different audience)

Publishing to the official registry (Step 2) makes several of these index you automatically; then you
**claim** the listing to control the description/links.

| Directory | How to list | URL |
|---|---|---|
| **mcp.so** (largest; Claude Desktop users browse it) | "Submit" button / open a GitHub issue with name, description, repo | <https://mcp.so/> |
| **MCP.Directory** | submit form; auto-pulls GitHub metadata, publishes within ~24h | <https://mcp.directory/submit> |
| **Smithery.ai** (agent-framework users) | connect the GitHub repo / submit form | <https://smithery.ai/> |
| **Glama.ai/mcp** | auto-crawls → **claim** your server for the admin panel & "verified owner" | <https://glama.ai/mcp/servers> |
| **PulseMCP** | auto-crawls → claim / submit | <https://www.pulsemcp.com/> |
| **awesome-mcp-servers** (GitHub list) | open a Pull Request adding an entry | <https://github.com/punkpeye/awesome-mcp-servers> |

## Step 4 (optional) — Automate + extras

- **CI auto-publish:** `.github/workflows/publish.yml` builds + publishes to PyPI (trusted publishing)
  and to the MCP Registry (GitHub OIDC) whenever you cut a GitHub Release. No stored secrets.
- **Claude Desktop Extension (`.mcpb`):** bundle the server as an MCPB for one-click install in Claude
  Desktop, and register it with `"registryType": "mcpb"`. Optional; the PyPI/`uvx` path already works in
  Claude Desktop / `.mcp.json`.

## After publishing — Claude Desktop config
```json
{ "mcpServers": { "ovito": { "command": "uvx", "args": ["ovito-mcp"],
  "env": { "OVITO_DATA_ROOT": "/path/to/data" } } } }
```

## Trademark note
`ovito-mcp` uses the OVITO name descriptively (community tool, like `vmd-mcp`/`pymol-mcp`). If OVITO GmbH
objects, the fallback repo/package name is e.g. `mdcages-mcp` or `hydra-mcp` — update `name`/`server.json`
accordingly.
