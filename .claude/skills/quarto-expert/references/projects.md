# Quarto Projects Reference

## Project Types

```yaml
# _quarto.yml
project:
  type: default    # single-file or loose collection
  # type: website
  # type: book
  # type: manuscript
```

## Website Project

```yaml
project:
  type: website
  output-dir: _site

website:
  title: "My Site"
  navbar:
    left:
      - href: index.qmd
        text: Home
      - href: about.qmd
      - text: Articles
        menu:
          - href: articles/post1.qmd
          - href: articles/post2.qmd
    right:
      - icon: github
        href: https://github.com/user/repo
  sidebar:
    style: floating
    contents:
      - section: "Getting Started"
        contents:
          - intro.qmd
          - setup.qmd

format:
  html:
    theme: cosmo
    toc: true
```

## Book Project

```yaml
project:
  type: book
  output-dir: _book

book:
  title: "Book Title"
  author: "Author"
  date: today
  chapters:
    - index.qmd
    - intro.qmd
    - part: "Part I"
      chapters:
        - chapter1.qmd
        - chapter2.qmd
    - references.qmd

bibliography: references.bib

format:
  html:
    theme: cosmo
  pdf:
    documentclass: scrreprt
```

## Freeze and Cache Strategy

```yaml
# _quarto.yml — freeze all computations
execute:
  freeze: auto      # re-run only if source changes
  # freeze: true    # never re-run (use stored results)
  # freeze: false   # always re-run
```

- `freeze: auto` is recommended for collaborative projects — stores results in `_freeze/`
- Commit `_freeze/` to version control so collaborators don't need to re-execute
- `cache: true` (chunk-level) is different — uses knitr/jupyter caching, not Quarto's freeze

## Profile-based Configuration

```yaml
# _quarto.yml
profile:
  default: dev

format:
  html:
    toc: true
```

```yaml
# _quarto-dev.yml
execute:
  echo: true
  cache: false
```

```yaml
# _quarto-prod.yml
execute:
  echo: false
  freeze: true
```

Activate: `quarto render --profile prod`

## Shared Metadata Inheritance

Keys in `_quarto.yml` are merged into all documents. Document-level YAML overrides project-level.

```yaml
# _quarto.yml — applies to all docs
execute:
  warning: false
  message: false
format:
  html:
    theme: cosmo
    toc: true
```

## Listing Pages (for blogs/article indexes)

```yaml
# index.qmd
---
title: "Articles"
listing:
  contents: posts          # directory of .qmd files
  sort: "date desc"
  type: default            # default | table | grid
  categories: true
  feed: true               # generate RSS
---
```
