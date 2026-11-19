# CLAUDE.md

## Marine-Alexandria Corpus (MCP)

- When searching the marine-alexandria corpus, phrase `search_corpus` queries as full natural-language questions, not keyword lists; retrieval is semantic.

## Conventions

- **Body-FSD end-to-end internally.** `+x = forward, +y = starboard,
  +z = down`. 
- **`F_body[0] < 0` for a forward-moving boat at α=0** (drag opposes
  motion). No wind-tunnel-sign LL output.

## Math Discipline

- Cross-check against the corpus before committing new physics. Use the MCP tool.
- Do not invent physics. Every equation, composition, sigmoid, or threshold in a physics spec must trace to a paper in the corpus. Surface gaps instead of papering over them.


## Style

- Commits: short subject plus load-bearing facts and numbers. Skip narrative. One line, no co-author.
- Refactors delete the old surface and migrate callers in the same commit. No back-compat shims.
- Try to use at least 80% ASD-STE100 Simplified Technical English, especily for comment, report and documentation
