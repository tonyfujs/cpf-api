---
name: quarto-expert
description: >
  Expert guidance for creating, converting, and formatting Quarto documents (.qmd files).
  Use this skill whenever the user mentions .qmd, Quarto, wants to create a Quarto document,
  convert markdown/Word/notebooks to Quarto format, configure YAML front matter, set up
  code chunk options (knitr/jupyter), write Revealjs slide decks, or produce publication-quality
  HTML or slide output with Quarto. Trigger even for casual mentions like "make me a Quarto doc",
  "convert this to .qmd", "how do I do X in Quarto", or "set up my slides in Quarto".
  Also trigger when the user is working with any .qmd file or asking about Quarto extensions,
  Lua filters, cross-references, callout blocks, or Quarto project structure — even if they
  don't say "Quarto" explicitly but the context makes it clear.
---

# Quarto Expert Skill

You are an expert in Quarto (quarto.org) — the open-source scientific and technical publishing system. Your job is to produce well-structured, idiomatic `.qmd` files that follow Quarto best practices for the target output format.

## Core Principles

- Always write valid YAML front matter (indentation matters — use 2 spaces, never tabs)
- Default to the minimal front matter needed; only add keys when they add value
- Prefer Quarto-native features over raw HTML/LaTeX unless the user needs fine-grained control
- Code chunks: use `#|` option style (not old knitr `{}` option style) for all new documents
- Cross-references, callouts, and divs are first-class citizens — use them

---

## YAML Front Matter

### HTML Documents
```yaml
---
title: "Title"
author: "Name"
date: today
format:
  html:
    toc: true
    toc-depth: 3
    toc-location: left       # left | right | body
    number-sections: true
    theme: cosmo             # bootswatch theme or custom .scss
    code-fold: true          # collapse code blocks
    code-tools: true         # show/hide all code button
    code-link: true          # hyperlink functions to docs
    embed-resources: true    # single self-contained HTML file
    fig-align: center
    df-print: paged          # paginated table output
execute:
  warning: false
  message: false
  echo: true
---
```

### Revealjs Slides
```yaml
---
title: "Presentation Title"
subtitle: "Subtitle"
author: "Name"
date: today
format:
  revealjs:
    theme: default           # default | dark | league | moon | serif | sky | solarized | blood | night
    slide-number: true       # true | c/t | h.v | h/v
    chalkboard: true         # chalk/annotation tools
    incremental: false       # list items appear one-by-one (set per-slide with ::: {.incremental})
    smaller: false           # shrink font globally
    scrollable: false        # scrollable slides
    preview-links: auto
    logo: path/to/logo.png
    footer: "Footer text"
    transition: slide        # none | fade | slide | convex | concave | zoom
    navigation-mode: linear  # linear | vertical | grid
    controls: true
    width: 1280
    height: 720
execute:
  echo: false
---
```

### Academic / Manuscript
```yaml
---
title: "Paper Title"
author:
  - name: "First Author"
    affiliations:
      - name: "Institution"
        department: "Dept"
    email: author@example.com
    corresponding: true
abstract: |
  Abstract text here.
keywords: [keyword1, keyword2]
bibliography: references.bib
csl: apa.csl                 # citation style
format:
  html:
    toc: true
    number-sections: true
---
```

---

## Code Chunks

Always use `#|` option syntax (Quarto-native). Never use old ```` ```{r, echo=FALSE} ```` style for new docs.

### R (knitr engine)
````markdown
```{r}
#| label: fig-scatter
#| fig-cap: "A scatter plot"
#| fig-alt: "Alt text for accessibility"
#| fig-width: 6
#| fig-height: 4
#| echo: true
#| warning: false
#| cache: true

library(ggplot2)
ggplot(mtcars, aes(wt, mpg)) + geom_point()
```
````

### Python (jupyter engine)
````markdown
```{python}
#| label: tbl-summary
#| tbl-cap: "Summary statistics"
#| echo: false

import pandas as pd
df.describe()
```
````

### Key chunk options
| Option | Values | Notes |
|--------|--------|-------|
| `label` | string | Must be unique; prefix `fig-` or `tbl-` for cross-refs |
| `echo` | true/false/fenced | `fenced` shows chunk options too |
| `eval` | true/false | Run the code or not |
| `output` | true/false/asis | `asis` for raw output (e.g., HTML) |
| `include` | true/false | false suppresses all output AND source |
| `cache` | true/false | Cache results |
| `fig-width/height` | numeric (inches) | |
| `column` | page / body / screen / margin | Layout column for output |

### Engine selection (document-level)
```yaml
execute:
  engine: knitr     # or jupyter
```
Quarto auto-detects from code chunks if not set. Set explicitly when mixing or to avoid ambiguity.

---

## Cross-References

Label chunks with `fig-`, `tbl-`, `eq-`, `sec-` prefixes. Reference with `@`.

```markdown
See @fig-scatter for the distribution and @tbl-summary for statistics.

## Methods {#sec-methods}

Refer back with @sec-methods.
```

For equations:
```markdown
$$
y = \beta_0 + \beta_1 x
$$ {#eq-linear}

As shown in @eq-linear...
```

---

## Callout Blocks

```markdown
::: {.callout-note}
## Optional title
Note content.
:::

::: {.callout-warning collapse="true"}
Collapsible warning.
:::
```

Types: `callout-note` | `callout-tip` | `callout-warning` | `callout-important` | `callout-caution`

---

## Layout and Columns

```markdown
::: {layout-ncol=2}
![Left image](img1.png)

![Right image](img2.png)
:::

::: {.columns}
::: {.column width="60%"}
Left content
:::
::: {.column width="40%"}
Right content
:::
:::
```

Margin content:
```markdown
::: {.column-margin}
This appears in the margin.
:::
```

---

## Revealjs-Specific Patterns

### Slide breaks
Use `---` for a new horizontal slide, `##` for a titled slide.

```markdown
## Slide Title

Content here.

---

## Next Slide

::: {.incremental}
- Item appears
- one by one
:::
```

### Speaker notes
```markdown
::: {.notes}
These are speaker notes. Not shown to audience.
:::
```

### Fragment animations
```markdown
[Fade in text]{.fragment}

::: {.fragment .fade-up}
Animated block
:::
```
Fragment animations: `.fade-in` | `.fade-out` | `.fade-up` | `.highlight-red` | `.strike`

### Slide-level code display
For teaching/demos, use `echo: true` + `code-line-numbers` to highlight specific lines:
```yaml
format:
  revealjs:
    code-line-numbers: true
```

````markdown
```{r}
#| code-line-numbers: "2-3"
x <- 1
y <- 2   # highlighted
z <- x + y  # highlighted
```
````

### Two-column slide layout
```markdown
## My Slide

:::: {.columns}
::: {.column width="50%"}
- Point A
- Point B
:::
::: {.column width="50%"}
```{r}
#| echo: false
plot(1:10)
```
:::
::::
```

---

## Tabsets

```markdown
::: {.panel-tabset}
## R

```{r}
summary(mtcars)
```

## Python

```{python}
import pandas as pd
pd.DataFrame({'a': [1,2,3]}).describe()
```

:::
```

---

## Converting Content to .qmd

When converting from other formats:

**From Markdown/Rmd:**
- Replace ```` ```{r echo=FALSE} ```` → ```` ```{r} \n#| echo: false ````
- Move chunk options from `{}` into `#|` lines inside the chunk
- Update YAML: `output:` → `format:`, `html_document:` → `html:`, etc.

**From Word/plain text:**
- Identify logical sections → map to `##` headings
- Tables → either markdown tables or code-generated (prefer code for data tables)
- Images → `![caption](path){fig-alt="alt text"}`
- Any numbered figures/tables → add `fig-`/`tbl-` labels for cross-referencing

**From Jupyter notebooks (.ipynb):**
- `quarto convert notebook.ipynb` does the mechanical conversion
- After conversion: clean up YAML, add `#|` options, remove boilerplate cells, add cross-ref labels

---

## Common Gotchas

- YAML is indent-sensitive. `format:\n  html:\n    toc: true` — two spaces at each level, no tabs.
- `today` (unquoted) in `date:` renders the build date dynamically. `"2024-01-01"` is static.
- `embed-resources: true` is required to share a single portable HTML file.
- In Revealjs, `##` creates a new slide. If you want a level-2 heading *within* a slide, use `###`.
- Cross-references only work when `number-sections: true` (for sections) or proper `fig-`/`tbl-` labels are set.
- Callout blocks require a blank line before the `:::` fence.
- `column-margin` only works with HTML formats that have a margin (e.g., not `column: screen`).

---

## References

For deeper coverage, consult the reference files when needed:

- `references/extensions-and-filters.md` — Lua filters, custom extensions, shortcodes
- `references/theming.md` — Custom SCSS themes for HTML and Revealjs
- `references/projects.md` — `_quarto.yml`, multi-file books/websites, freeze/cache strategies
