# Quarto Theming Reference

## HTML Themes

### Built-in Bootswatch themes
`default` | `cerulean` | `cosmo` | `cyborg` | `darkly` | `flatly` | `journal` | `litera` | `lumen` | `lux` | `materia` | `minty` | `morph` | `pulse` | `quartz` | `sandstone` | `simplex` | `sketchy` | `slate` | `solar` | `spacelab` | `superhero` | `united` | `vapor` | `yeti` | `zephyr`

### Custom SCSS — layered approach
```yaml
format:
  html:
    theme:
      - cosmo           # base theme
      - custom.scss     # your overrides
```

### `custom.scss` structure
```scss
/*-- scss:defaults --*/
// Override Bootstrap/Quarto SCSS variables BEFORE compilation
$font-family-sans-serif: "Inter", sans-serif;
$headings-font-family: "Playfair Display", serif;
$body-bg: #fafafa;
$link-color: #2c7be5;
$primary: #2c7be5;

/*-- scss:rules --*/
// Add arbitrary CSS rules AFTER compilation
.callout-note {
  border-left-color: $primary;
}

h1, h2 {
  border-bottom: 2px solid $primary;
  padding-bottom: 0.3em;
}

// Target code blocks
pre.sourceCode {
  background-color: #f8f9fa;
}
```

### Key SCSS variables
| Variable | Controls |
|----------|----------|
| `$body-bg` | Page background |
| `$body-color` | Default text color |
| `$font-size-base` | Base font size (default: 1rem) |
| `$font-family-sans-serif` | Body font |
| `$headings-font-family` | Heading font |
| `$link-color` | Link color |
| `$primary` | Bootstrap primary color (buttons, accents) |
| `$navbar-bg` | Navbar background |
| `$navbar-fg` | Navbar foreground |
| `$sidebar-bg` | TOC sidebar background |

---

## Revealjs Themes

### Built-in themes
`default` | `dark` | `league` | `moon` | `night` | `serif` | `simple` | `sky` | `solarized` | `blood`

### Custom Revealjs theme
```yaml
format:
  revealjs:
    theme: [default, custom-reveal.scss]
```

```scss
/*-- scss:defaults --*/
$body-bg: #1a1a2e;
$body-color: #eee;
$link-color: #e94560;
$presentation-heading-font: "Montserrat", sans-serif;
$presentation-font-size-root: 40px;

/*-- scss:rules --*/
.reveal .slide-number {
  font-size: 0.6em;
  color: $link-color;
}

.reveal h2 {
  text-transform: none;   // disable ALL-CAPS default on some themes
}

// Style a custom div class
.highlight-box {
  background: rgba(255,255,255,0.1);
  border-radius: 8px;
  padding: 1em;
}
```

### Key Revealjs SCSS variables
| Variable | Controls |
|----------|----------|
| `$presentation-heading-font` | Slide heading font |
| `$presentation-font-size-root` | Base font size |
| `$presentation-heading-color` | Heading color |
| `$presentation-line-height` | Line height |
| `$background-color` | Slide background |
