# Architecture Diagrams

Each `.drawio.png` is both the image and the source. GitHub renders it, Confluence
embeds it, and draw.io opens it as an editable diagram. There is no second file to
keep in step.

| File | Title | Shows | Notation |
| --- | --- | --- | --- |
| `1.context.drawio.png` | System Context Diagram: The DevOps Pipeline | Who uses the pipeline, what it connects to and what it produces. | C4 level 1 |
| `2.pipeline_overview.drawio.png` | Container Diagram: The DevOps Pipeline | The pieces that make up the standard and how a service connects to them. | C4 level 2 |
| `3.pipeline_components.drawio.png` | Component Diagram: The Shared Pipeline Workflow | What runs inside the shared pipeline workflow, in what order, and what each part reads or writes. | C4 level 3 |
| `4.responsibilities.drawio.png` | Who Owns What in the Pipeline Standard | Who holds each responsibility, and which ones nobody holds yet. The standard is owned by the UKHSA DevOps team, per ADR-019. | None claimed |
| `5.current_and_target_state.drawio.png` | A Service Before and After the Standard | One example of a current state, and what the standard gives every service. | None claimed |
| `6.tooling.drawio.png` | Tools the Pipeline Uses | The tool each step calls, and where a tool is not yet chosen. | None claimed |
| `7.where_the_code_lives.drawio.png` | Container Diagram: The Pipeline Repository | One repository, everything in it released under one version, and how a service picks it up. | C4 level 2 |

ADR numbers in this file refer to the decision register in Confluence. The
repository keeps its own ADRs in `docs/adr/`, numbered separately, so the same
number means different things in the two places.

Four diagrams are C4 and say so in the title. The other three are not, and no
notation is claimed on them. ADR-015 holds the reasoning.

Confluence holds the published image. This folder holds the source. If the two
disagree, this folder is right.

## Reading the Diagrams

Every diagram carries its own legend, because the boundary changes between levels
and so does what each shape means. Read the legend on the diagram in front of you
rather than carrying one across the set.

Four conventions hold across all seven:

- A pill is a person or a role. Nothing else is a pill, so it reads the same in
  black and white and to a colour blind reader.
- A dashed outline means something is not settled or not chosen. Group boundaries
  are solid, so a dashed line only ever means the one thing.
- Lines run horizontally or vertically, never at an angle, and point the way the
  work travels. Where every line on a diagram means the same thing, the subtitle
  says what it means once instead of repeating it on each line.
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

## Editing

Open the file at [app.diagrams.net](https://app.diagrams.net) or with the VS Code
Draw.io Integration extension. Both read the diagram out of the PNG.

Saving from the VS Code extension keeps the source embedded. Exporting from
app.diagrams.net does not unless you tick **Include a copy of my diagram** in the
export dialogue. Untick it and the source is gone with no warning, so check the
file still opens as an editable diagram before you raise the pull request.
