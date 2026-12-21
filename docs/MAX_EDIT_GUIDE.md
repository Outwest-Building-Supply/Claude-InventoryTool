# Changing the planner yourself: a one-page guide

For Max and Hugh. There are two ways to change how the Replenishment Planner behaves. Pick by what you want to change.

## 1. The Rules tab (no code)

Use the **Rules** tab in the dashboard for day-to-day rules:

- min / max overrides for an item at a yard
- skips and holds (not stocked, sell down, one-time holds with an end date)
- pack, pallet and order-by sizes
- vendor minimums and vendor notes
- hub items and history merges
- storage caps, yards, people and email routing

How it works:

1. Open the dashboard, go to **Rules**, pick a group on the left, then a table.
2. Find the rule with the search box or the Status / Yard filters.
3. Click **Edit** on a row, or **+ Add Rule**. Fill in the form. Every change needs a short answer to "Why are you making this change?".
4. Click **Review change**, check the before / after list, then **Save change**.
5. The change takes effect on the **next nightly run (3:11 AM ET)**.

Good to know:

- Only people on the editor list can change rules (the `PLANNER_RULE_EDITORS` setting). Everyone else who can sign in can view them.
- Every change is kept in **Recent changes** with who, when, why and what changed. **Revert** undoes one change in one click (it asks first). If the rule was changed again afterwards, revert the newer change first.
- Pending and open-question rules need a question number like `Q12`; active and retired rules must not have one. Retiring a rule needs a decision reference ("who decided and when"). Min cannot be above max, and numbers cannot be negative. The form tells you when something is off.
- Only one **active** min / max override per yard and item. Retire or edit the old one instead of adding a second.
- **System Formulas & Process Rules** are read-only. They describe math and checks built into the code; changing them is a code change (section 2).

## 2. Claude Code with your own Claude subscription (code changes)

Use this for anything the Rules tab cannot do: screen tweaks, a new tab or report, a formula or logic change.

1. Open **Claude Desktop** (Code) or **claude.ai/code** and choose the repository **Outwest-Building-Supply/Claude-InventoryTool**.
2. Describe the change in plain words: what you see now, what you want instead, and an example (for example "on the Buyer sheets tab, add a column for days of cover").
3. Claude works on its own branch and opens a **pull request**. It never changes `main` directly.
4. On the pull request, check that:
   - the **tests** and **dashboard** checks are green, and
   - the **Vercel Preview** link shows the change working the way you want.
5. If it is right, **merge** the pull request. If not, tell Claude what to fix in the same session; it updates the same pull request.

Ask Graham first (do not do these yourself) for: sign-in and access rules, database changes (SQL migrations), anything that writes to BisTrack (the planner only ever reads from it), passwords or keys, and production deploys.

## Recommended GitHub protection for `main`

Set by a repository admin under Settings > Branches (this guide does not change any setting):

- Require a pull request before merging (no direct pushes to `main`).
- Require status checks to pass: **tests** and **dashboard**.
- Block force pushes and branch deletion on `main`.
- Optionally require the branch to be up to date before merging.
