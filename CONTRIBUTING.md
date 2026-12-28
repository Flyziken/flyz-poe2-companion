# Contributing

Issues and pull requests are welcome. Describe the actual problem, steps to reproduce, expected behavior and application/game versions. Use synthetic item text and redact names, local paths, API keys, chat history and account information.

For code changes, run `python -m unittest -v test_companion`. Keep deterministic checks separate from AI advice; user-confirmed record changes must not automate the game. Include tests for parser, validation and persistence changes. Avoid embedding third-party game assets, guide content or downloaded catalogs.

For UI changes, check both a desktop viewport and a narrow companion window. Preserve keyboard accessibility and do not rely solely on color for status. Do not claim unsupported game calculations or trade values.
