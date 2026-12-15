# Vendored markdown-it-py + mdurl

`markdown_it/` and `mdurl/` are verbatim copies (minus `__pycache__`) of:

- **markdown-it-py 4.2.0** — MIT, Copyright (c) 2020 ExecutableBookProject
  (`markdown_it/LICENSE`), itself a port of markdown-it (MIT,
  `LICENSE.markdown-it`).
- **mdurl 0.1.2** — MIT (`mdurl/LICENSE`).

Vendored because the toolkit is consumed as a sibling `src` checkout by
host applications whose venvs this repository does not own — a pip
dependency here would either not exist (observed live) or force installs
into foreign environments. The ONLY local change is one import line in
`markdown_it/common/normalize_url.py` (`from sli_ui_toolkit._vendor import
mdurl` instead of `import mdurl`), so the vendored tree is self-contained.
To update: copy a newer release over both directories, re-apply that one
line, keep the LICENSE files.
