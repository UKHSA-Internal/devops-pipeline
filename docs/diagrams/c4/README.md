# C4 Diagrams

Four of the seven architecture diagrams are C4. They are modelled in one file,
`workspace.dsl`, and Structurizr draws them. The other three are not C4 and are
covered by [the diagrams README](../README.md).

| Diagram | Level | View in `workspace.dsl` |
| --- | --- | --- |
| `1.context.png` | C4 level 1, system context | `1-context` |
| `2.pipeline_overview.png` | C4 level 2, container | `2-pipeline-overview` |
| `3.pipeline_components.png` | C4 level 3, component | `3-pipeline-components` |
| `7.where_the_code_lives.png` | C4 level 2, container | `7-where-the-code-lives` |

## What These Diagrams Are For

The architecture function reads this set to understand the pipeline standard.
That is the audience. ADR-015 in the Confluence register holds which diagrams
claim C4 and why the other three claim no notation.

C4 describes software at four levels of detail. Level 1 is the system and who
uses it. Level 2 is the pieces inside it. Level 3 is what sits inside one of
those pieces. Level 4 is code and we do not draw it. A reader picks the level
that answers their question.

## Why Structurizr

The four diagrams overlap. Settings Checker appears on three of them, Settings
File on all four. Drawn separately they drift, and they had: before this change
one diagram said the Settings Checker stops a run before it starts and another
said errors fail the step.

Structurizr takes one model and renders several views of it. Describe an element
once and every diagram showing it agrees, because they are the same element.

The file is text, so a change arrives as a diff a reviewer can read. Draw.io
puts the model inside the picture, which keeps them together but leaves a
reviewer squinting at two images.

Draw.io stays for the three diagrams that are not C4. It is the approved tool and
nothing here changes that. Structurizr is not on the UKHSA Technology Tooling
list, which ADR-0011 in `docs/adr/` records.

## What You Need

Docker, or Java 21 and above.

The tooling was consolidated in 2026 into a single image,
`structurizr/structurizr`, which runs every command. Older guidance online points
at `structurizr/lite` and `structurizr/cli`. Both are archived, and the CLI one
no longer validates anything, so it fails silently if you use it.

The Makefile pins that image to a digest, set once in `STRUCTURIZR_IMAGE` at the
top. Everyone therefore renders and validates with the same build, which is what
lets the committed picture be reproduced from the model. Moving to a newer
Structurizr is a deliberate change: pull the image, take the digest it prints,
put it in the Makefile, rebuild the diagrams and commit them in the same change
so the pictures and the tool that made them stay together.

## Running It

From the repository root:

```
make diagrams-edit
```

Structurizr starts on `http://localhost:8080` reading this folder. The first run
pulls the image and takes a minute. Ctrl-C in the terminal stops it.

Leave the browser open while you work. Edit `workspace.dsl`, save, refresh the
page, and the diagram redraws.

To check the file parses without starting the server:

```
make diagrams-check
```

Silence means it is valid. A problem prints the line number.

### Without Docker

Structurizr also ships as a `.war` for Java 21 and above. Download
`structurizr.war` from <https://docs.structurizr.com/binaries> and point it at
this folder:

```
java -jar structurizr.war local /full/path/to/docs/diagrams/c4
```

Same page, same port. Both make targets assume Docker, so this route is run by
hand. On a Mac `/usr/bin/java` is a stub that reports no runtime until a JDK is
installed.

## Scenario One: Changing What a Box Says

The Verify step should mention the timeout.

1. `make diagrams-edit`, then open `http://localhost:8080`.
2. Find the line in `workspace.dsl`:

   ```
   verify = component "Verify" "Calls the health endpoint."
   ```

   First string is the name, shown in bold. Second is the description under it.
3. Change the description, save the file.
4. Refresh the browser.
5. Export the picture and commit it with `workspace.dsl`.

Check what you wrote is true of the standard before you commit it. These
diagrams describe how the standard works, and the architecture function reads
them as a statement of that.

## Scenario Two: Adding a Box to a Diagram

A new step, Sign, runs between Build and Deploy.

1. Add the component inside the `sharedPipelineWorkflow` container:

   ```
   sign = component "Sign" "Signs the built image."
   ```

2. Wire it into the sequence, in the relationships block lower down. Point the
   existing Build relationship at it and add one onward:

   ```
   pipeline.sharedPipelineWorkflow.build -> pipeline.sharedPipelineWorkflow.sign "Then"
   pipeline.sharedPipelineWorkflow.sign -> pipeline.sharedPipelineWorkflow.deploy "Then"
   ```

3. Remove the old Build to Deploy relationship, or the diagram shows both routes.
4. Refresh and look at the whole diagram. One new element rearranges everything,
   because the layout is worked out afresh on every render.
5. Export and commit.

The component view uses `include *`, so a new component appears without being
listed. The container views name their elements one by one, so adding a
container there means adding it to the `include` line as well.

## Scenario Three: Adding a Diagram

A component view of the Settings Checker.

1. Add the components inside the `settingsChecker` container:

   ```
   settingsChecker = container "Settings Checker" "..." "Python" {
       ruleSet = component "Rule Set" "The rules a settings file is checked against."
       reportWriter = component "Report Writer" "Writes the report a reviewer reads."
   }
   ```

2. Add a view in the `views` block:

   ```
   component pipeline.settingsChecker "8-settings-checker" "What the Settings Checker is made of." {
       include *
       autoLayout lr
       title "Component Diagram: The Settings Checker"
   }
   ```

   Three things that are easy to miss. The first string after the container is
   the view's identifier, which becomes the export filename, so pick it once and
   leave it. Without an `autoLayout` line the elements pile up in a corner. And
   without a `title` Structurizr makes one from the view type and the element in
   scope, which is how two of our views ended up both called "Container View: The
   DevOps Pipeline".
3. Refresh. The diagram appears in the list on the left.
4. Export it, then add a row to the table at the top of this file and a row to
   [the diagrams README](../README.md).
5. Commit it all together.

## Layout

Every view ends with `autoLayout lr`, which arranges it left to right along the
direction the arrows point. `tb` runs it top to bottom instead.

Two optional numbers follow the direction, as in `autoLayout lr 200 150`. The
first is the gap between columns, the second the gap between boxes in the same
column. Smaller numbers pull everything together, which shortens the lines and
makes each box larger once the diagram scales to fit the page.

Dragging a box in the browser will not stick. Position comes from the model and
is recalculated on every render. If a diagram reads badly the cause is usually in
the model: an element at the wrong level, or a relationship pointing backwards.

## Styling

The `styles` block at the bottom of `workspace.dsl` sets the whole set. Teal
outline on white for anything inside the pipeline, blue for a person, grey fill
for anything the pipeline reads or writes. [The diagrams README](../README.md)
carries the colour table, which the three draw.io diagrams follow too.

The `properties` block at the top of `views` turns off the diagram metadata,
which is the last modified date and version Structurizr otherwise paints in the
corner. Git holds both, and a date stamped on the picture changes the exported
file every time it is rebuilt.

## Exporting the Pictures

Open a diagram in the browser and export it as a PNG, into `docs/diagrams/` under
the filename in the table at the top of this file.

The picture is a build output. Nothing checks that a committed one still matches
the model, so export after a change and commit the two together.

## Security

Structurizr runs on your own machine, reads this folder and serves a page on
localhost. No part of the pipeline depends on it at run time.

Do not use the public Structurizr playground and do not push a workspace to the
Structurizr cloud service, which closed on 30 September 2026 in any case. Either
means putting UKHSA architecture on a third party's server.

Pulling the container image from Docker Hub is the one outbound call this folder
needs. Whether the image makes any other call while running has not been checked,
so check it before this is used on anything sensitive.

That pull is pinned to a digest. A tag can be moved to point at different
content, so an unpinned pull takes whatever is behind the name on the day. A
digest is a hash of the image itself: Docker either gets those exact bytes or
refuses. It is the same reason the release workflow pins its shared action
references to a source commit.

The content rules are the same as for any diagram here. No account numbers, no
ARNs, no tenant identifiers, no endpoints, and nothing still to agree drawn as
though it were settled.

## Reference

Structurizr's own documentation covers anything this file does not.

- DSL language reference: <https://docs.structurizr.com/dsl/language>
- Running it locally: <https://docs.structurizr.com/local/quickstart>
- The C4 model: <https://c4model.com>

## Ownership

The DevOps admin team manages this folder and reviews changes to it the same way
as changes to the shared pipeline code.

## Files

`workspace.dsl` holds the model, the four views and the styling. It is the only
file anyone edits.

Pressing **Save workspace** in the browser writes a `workspace.json` next to it.
Git ignores that file deliberately, since layout comes from the `autoLayout`
lines and a stored copy would compete with them.
