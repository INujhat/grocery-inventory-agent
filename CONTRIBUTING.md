# Contributing

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

Code must run on Python 3.11 or newer.

## Branches

Name branches `<type>/<name>-<topic>`, where type is `feature`, `fix`, `docs` or `chore`.
Pull the latest `main` before branching.

When your work depends on an unmerged branch, branch from it and open the pull request
against it. After the parent merges, retarget the child to `main`. Use merge commits so
that dependent branches do not need rewriting.

## Commits

Use [Conventional Commits](https://www.conventionalcommits.org/): `type(scope): summary`.

- One logical change per commit.
- Imperative summary, under 72 characters.
- A body that explains why the change was made.

## Pull requests

1. Open an issue first, or pick an existing one.
2. Fill in the pull request template, including real test output.
3. Get one review. Tests must pass.
4. Do not merge your own feature pull request.

## Ground rules

- One owner per file. Ask the owner, or open an issue, before changing their file.
- Only `inventory.py` reads or writes inventory data. `db.py` owns the schema and connection.
- Changes to `docs/CONTRACT.md` need approval from the whole team.
- Never commit databases, `.env` files, virtual environments or unredacted receipts.
  Blur names, card digits and loyalty numbers before committing any receipt image.
