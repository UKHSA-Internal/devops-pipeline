# 11. Generate the C4 diagrams from source with Structurizr

* **Status:** Proposed
* **Date:** 2026-12-14

## Context
Two registers hold decisions for this work. Architecture decisions live in the
Confluence register for the DevOps Pipelines space. Engineering decisions live
here in `docs/adr/`. They are numbered separately, so ADR-014 means different
things in the two places. Every reference below is to the architecture register
unless it says otherwise.

Architecture ADR-014, Diagram Source Lives in the Repository, put the diagram
source inside the picture. Each `.drawio.png` carries the model in a `tEXt`
chunk, so draw.io reopens it and Confluence embeds the same file. It chose
draw.io over PlantUML and Structurizr on one count, which it states plainly:
draw.io is on the UKHSA Technology Tooling list and the text formats are not. It
also states what that cost: a text format is diffable, which it calls the real
argument against the decision, and it accepts that a reviewer looks at the image
instead of the diff. It writes its own supersession trigger: a new record
supersedes it if a text format reaches the approved tooling list, or if service
teams take on their own diagrams.

Three things have happened since.

The script that produced the current set was not kept, so there is no repeatable
way to rebuild a diagram. Changing a label means opening draw.io, which puts the
work outside the pull request that should be reviewing it.

Four of the seven diagrams are C4, and they share elements. The Settings Checker
appears on three of them and the Settings File on four. Seven separate drawings
have no way to agree with each other, and today they do not: diagram 2 describes
the Settings Checker as stopping a run before it starts, while diagram 3 says
errors fail the step. Diagram 3 is right.

Generating a picture from a text model introduces a failure this set does not
have today: the committed picture is an output, and nothing checks that it still
matches the source it came from. A model change without a rebuilt picture leaves
the two describing different things.

## Decision
- The four C4 diagrams are modelled in one file, `docs/diagrams/c4/workspace.dsl`,
  in Structurizr DSL. One model, four views.
- Layout is declared in the model. Every view carries an `autoLayout` line, so
  the picture arranges itself identically for anyone who renders it. No
  `workspace.json` is committed and the path is in `.gitignore`.
- Structurizr runs locally, from a container or a jar, using the consolidated
  `structurizr/structurizr` image. The public playground is not used. The hosted
  cloud service closed on 30 September 2026, so no hosted route exists.
- `make diagrams-edit` starts the local server against that folder.
  `make diagrams-check` validates the DSL.
- The pictures are exported from Structurizr and committed as `docs/diagrams/*.png`, so
  GitHub and Confluence have something to show.
- The three diagrams that are not C4 stay in draw.io as `.drawio.png`, with the
  model embedded, exactly as architecture ADR-014 set out.
- The C4 files lose the `.drawio` part of their name, because they are no longer
  draw.io files and opening them in draw.io would produce a drawing with no
  source behind it.

This does not meet architecture ADR-014's supersession trigger. Structurizr is
not on the Technology Tooling list, and nothing here puts it there.

## Alternatives considered
- **Leave the C4 diagrams hand-drawn:** no new tooling and no approval question,
  but no diagram change is reviewable, nothing can be rebuilt, and the four
  diagrams carry on disagreeing with each other.
- **A Python spec per diagram, emitting draw.io XML and an SVG from one geometry:**
  built and working on this branch before this record replaced it. It keeps
  draw.io and the embedded source, so it needs no approval. It was dropped
  because it is tooling we would own and maintain, it describes each diagram
  separately so shared elements can still diverge, and it claims no notation that
  an enterprise architecture reviewer would recognise.
- **PlantUML or Mermaid:** also absent from the Technology Tooling list, so the
  approval question is the same, and neither carries a C4 model that several
  views are drawn from.
- **The public playground:** no local tooling to install, and UKHSA architecture
  on a third party's server. Declined. The hosted cloud service was the other
  such option and it closed on 30 September 2026.
- **Manual layout, committed as `workspace.json`:** better looking diagrams,
  because a person places every box. Declined because the layout is only recorded
  for a view somebody opened in the browser before saving, so editing one view
  silently drops the positions on the others. It also puts a second answer to
  where things sit next to the model, and a large generated file into every
  diff. A picture that cannot be regenerated from the source alone is the problem
  this record exists to solve.

## Consequences
- A C4 diagram change is a code change, reviewable as a diff in a pull request.
- The four C4 diagrams cannot contradict each other on anything they share,
  because they are four views of one model.
- The embedded-source property goes for those four. A committed `.png` is a plain
  picture with nothing inside it, so a picture can be committed that no longer
  matches `workspace.dsl`. Nothing in this record prevents it, and review is what
  catches it.
- Anyone changing a C4 diagram needs Docker, or Java 21 and above. Anyone reading
  one needs a browser.
- Layout is the layout engine's, not a person's. It is steered by the direction
  and spacing on each `autoLayout` line and no further. A diagram that needs a
  particular arrangement to make sense will not get one.
- Adding or removing an element rearranges the whole diagram, so a one word
  change can produce a large visual diff in the committed picture.
- Structurizr consolidated its tooling in 2026. `structurizr/lite` and
  `structurizr/cli` are archived and the CLI image no longer validates, so both
  targets use `structurizr/structurizr`, pinned to a digest so a render cannot
  change under the model. Moving to a newer build is a deliberate change that
  carries the rebuilt pictures with it.
- Two tools now draw the diagram set. The split follows the notation: C4 in
  Structurizr, everything else in draw.io.
- Structurizr sits outside the approved tooling list until the architecture
  function says otherwise.
