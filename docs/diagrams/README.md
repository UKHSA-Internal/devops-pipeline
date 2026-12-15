# Architecture Diagrams

Seven diagrams. Four are C4 and are modelled in `c4/workspace.dsl`, which
Structurizr renders. Three are not C4 and are drawn by hand in draw.io.

| File | Title | Shows | Notation | Drawn with |
| --- | --- | --- | --- | --- |
| `1.context.png` | System Context Diagram: The DevOps Pipeline | Who uses the pipeline, what it connects to and what it produces. | C4 level 1 | Structurizr |
| `2.pipeline_overview.png` | Container Diagram: The DevOps Pipeline | The pieces that make up the standard and how a service connects to them. | C4 level 2 | Structurizr |
| `3.pipeline_components.png` | Component Diagram: The Shared Pipeline Workflow | What runs inside the shared pipeline workflow, in what order, and what each part reads or writes. | C4 level 3 | Structurizr |
| `4.responsibilities.drawio.png` | Who Owns What in the Pipeline Standard | Who holds each responsibility, and which ones nobody holds yet. The standard is owned by the UKHSA DevOps team, per ADR-019. | None claimed | Draw.io |
| `5.current_and_target_state.drawio.png` | A Service Before and After the Standard | One example of a current state, and what the standard gives every service. | None claimed | Draw.io |
| `6.tooling.drawio.png` | Tools the Pipeline Uses | The tool each step calls, and where a tool is not yet chosen. | None claimed | Draw.io |
| `7.where_the_code_lives.png` | Container Diagram: The Pipeline Repository | One repository, everything in it released under one version, and how a service picks it up. | C4 level 2 | Structurizr |

ADR numbers in this file refer to the decision register in Confluence. The
repository keeps its own ADRs in `docs/adr/`, numbered separately, so the same
number means different things in the two places. ADR-015 holds which diagrams
claim C4 and why the others do not. ADR-0011 in `docs/adr/` holds why the C4 set
moved to Structurizr.

Confluence holds the published image. This folder holds the source. If the two
disagree, this folder is right.

## Reading the Diagrams

The three draw.io diagrams each carry their own legend, because the boundary
changes between levels and so does what each shape means. Read the legend on the
diagram in front of you and do not carry one across the set.

The four Structurizr diagrams have no legend drawn on them. Instead every box
says what it is underneath its name, as `[Software System]`, `[Container: Python]`
and so on. Structurizr exports a legend as a separate picture if one is wanted.

Conventions that hold across all seven:

- A person shape is a person or a role. Nothing else uses it, so it reads the
  same in black and white and to a colour blind reader.
- A dashed outline means something is not settled or not chosen. Group
  boundaries are solid, so a dashed line only ever means the one thing.
- Lines run horizontally or vertically and point the way the work travels.
- Colour is used the same way within a diagram and never on its own to carry
  meaning.

Diagram 5 shows one example of a service as it builds and deploys today. Every
service differs there, so the diagram does not name one. The lower lane is what
the standard gives any service.

Diagram 7 shows one release covering everything in the repository. ADR-018 holds
that decision and supersedes the three-stream model that ADR-004, One Repository
for the Shared Pipeline Code, originally set out.

The mapping from each box to its C4 element type sits on the Architecture Diagram
Set page in Confluence, which is where the enterprise architecture team reads it.

## Changing a C4 Diagram

Edit `c4/workspace.dsl` and render it with Structurizr. The steps, with three
worked scenarios, are in [c4/README.md](c4/README.md).

## Changing a Hand-Drawn Diagram

Open the file at [app.diagrams.net](https://app.diagrams.net) or with the VS Code
Draw.io Integration extension. Both read the diagram out of the PNG.

Saving from the VS Code extension keeps the source embedded. Exporting from
app.diagrams.net does not unless you tick **Include a copy of my diagram** in the
export dialogue. Untick it and the source is gone with no warning, so check the
file still opens as an editable diagram before you raise the pull request.

## Where the Two Sets Overlap

Diagram 6 names Check, Test, Scan, Build, Deploy and Verify. So does diagram 3,
and diagram 3 is now generated from `c4/workspace.dsl` while diagram 6 is drawn
by hand. A step added to the standard means changing both, in different tools,
and nothing catches it if you only change one.

This was true before the C4 set moved to Structurizr, because the two were
separate drawings then as well. Worth knowing before you edit either.

## Colour

The same palette runs across all seven diagrams.

| Colour | Used for |
| --- | --- |
| `#1F4E5F` | Outline of anything that is part of the thing being described |
| `#4A6FA5` | Outline of a person or a role |
| `#E6EBEE` fill, `#6B7480` outline | Anything the thing reads or writes, so it reads as outside |
| `#1A2733` | Titles |
| `#4A5560` | Supporting text and every line |

Two fills and three outlines, and that is the whole palette. A reader has one
distinction to learn: a solid teal outline means part of it, a grey fill means it
reads or writes it.

For the C4 set the palette is set once, in the `styles` block at the bottom of
`c4/workspace.dsl`. For the hand-drawn three it is set in the drawing.
