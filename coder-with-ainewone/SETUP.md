# Setup

1. Your `coder-with-ai/coder-with-ai` repo already exists. **First delete the old automation**, or it keeps
   committing every hour:
   `git rm -r .github/workflows .github/scripts profile`
2. Upload everything in this folder, including the hidden `.github` folder (after step 1).
3. Fill in `config.json`: links (full `https://` URL, or a plain email address) and projects.
   A project appears once it has a `name` and `problem`. Empty links are hidden.
4. Repo **Settings → Actions → General → Workflow permissions**: choose "Read and write".
5. **Actions → Update profile → Run workflow**. This fills the city, charts and tiles with real data.
6. Open your profile page and check it on desktop and phone, in light and dark theme.

**Optional `PROFILE_TOKEN` secret:** the built-in token is used by default. If your numbers look lower
than your profile graph, add a personal access token with `read:user` as a repository secret named
`PROFILE_TOKEN`. To count private work, also enable "Private contributions" in your profile settings.

If a data fetch fails, the run shows a warning and keeps the last good values.

**Local run:** `GITHUB_TOKEN=... python scripts/generate.py`
**Layout preview with fake data:** `python scripts/generate.py --sample ../preview`

GitHub disables scheduled workflows in repos with no activity for 60 days; re-enable it in the Actions tab.
