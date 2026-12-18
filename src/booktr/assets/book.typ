// BookTr — šablona knihy (preambule; obsah se připojuje programově)
#let small-page = "{{PAPER}}" == "a5"
#set page(paper: "{{PAPER}}", margin: if small-page { (x: 14.5mm, y: 17.5mm) } else { (x: 20mm, y: 22mm) }, numbering: "1")
// Písma pro znaky mimo Libertinus (arabština, hebrejština…): Times New Roman
// a Arial jsou ve Windows i v macOS a arabské písmo správně spojují. Bez
// seznamu by Typst vzal první systémové písmo se znakem, i bez spojování.
#set text(font: ("Libertinus Serif", "Times New Roman", "Arial", "Noto Naskh Arabic", "Noto Sans Hebrew", "DejaVu Sans"))
#set text(lang: "cs", size: {{FONT_SIZE}}pt, hyphenate: true)
#set par(justify: true, first-line-indent: 1.2em, spacing: 0.65em, leading: 0.58em)
#set smartquote(enabled: true)
#set footnote.entry(clearance: 0.8em, gap: 0.4em, indent: 1em)
#show footnote.entry: set text(size: calc.max(11pt, {{FONT_SIZE}}pt * 0.8))

// Kapitoly: nová stránka, titulek na střed, odsazení
#show heading.where(level: 1): it => {
  pagebreak(weak: true)
  v(if small-page { 1.25em } else { 2em })
  let heading-size = calc.min(1.35 * {{FONT_SIZE}}pt, if small-page { 28pt } else { 32pt })
  align(center, text(size: heading-size, hyphenate: false, weight: "bold", it.body))
  v(if small-page { 0.8em } else { 1.5em })
}

// Krátké oddíly (příručky, otázky a odpovědi): titulek bez nové stránky
#show heading.where(level: 2): it => {
  set par(justify: false)
  block(above: 1.6em, below: 0.9em, sticky: true,
    align(center, text(size: calc.min(1.2 * {{FONT_SIZE}}pt, if small-page { 24pt } else { 28pt }),
                       hyphenate: false, weight: "bold", it.body)))
}
