# A first session

In this walkthrough you import the Hello World policy from the Methodology Library, try importing schemas from an Excel workbook into a second policy, run Hello World in dry run, submit a project document and read it back. This uses the same policy as [First steps with Guardian](../guardian/getting-started/hello-world-tutorial.md), driven from the terminal and never published.

You need:

* gdn installed ([Installing gdn](installation.md)) and logged in as a Standard Registry ([Logging in](authentication.md)). A self-hosted instance and Managed Guardian Service work the same way here.
* The Hello World policy file at `Methodology Library/Tutorials/001-hello-world/Hello World.policy` in this repository. If you do not have a clone, download it:

  ```bash
  curl -L -o "Hello World.policy" \
    "https://raw.githubusercontent.com/hashgraph/guardian/develop/Methodology%20Library/Tutorials/001-hello-world/Hello%20World.policy"
  ```

* `jq` (optional), to extract ids from gdn's JSON output. Without it, you can copy the ids by hand.

Importing or creating a policy creates a Hedera topic, which the instance's operator account pays for. Everything after that runs in dry run and writes nothing to Hedera. The final step deletes both policies.

## 1. Check the session

```bash
gdn whoami
```

In the output, `role` should be `STANDARD_REGISTRY`. If gdn exits with status 2 and reports `no session`, log in first. If you keep more than one profile, `gdn profiles` shows which one is current. Every command below targets the instance in your current profile.

## 2. List the policies

```bash
gdn policy list --table
```

The table shows each policy's id, name, version and status. `DRAFT` policies can be edited, `DRY-RUN` policies are being tested, and `PUBLISH` policies are live on Hedera. On a shared instance this list can be long, and gdn reads every page of it.

## 3. Import the Hello World policy

```bash
gdn policy import "Hello World.policy"
```

The command prints the imported policy details as JSON:

```json
{
  "imported": 1,
  "policies": [
    {
      "id": "65f0c0ffee0000000000abcd",
      "name": "Hello World Policy",
      "status": "DRAFT",
      "topicId": "0.0.1234567",
      "version": null
    }
  ]
}
```

Save the id in a shell variable, because every later command needs it. Either copy it from the output above, or skip the command above and import the policy while capturing the id in one step:

```bash
POLICY=65f0c0ffee0000000000abcd
# or, in one step:
POLICY=$(gdn policy import "Hello World.policy" | jq -r '.policies[0].id')
```

A policy id is 24 hexadecimal characters. gdn refuses anything else before sending a request, because Guardian does not answer at all for an id it does not recognise.

## 4. Preview and import a schema workbook

When digitising a methodology of your own, you can define schemas in an Excel workbook and import them into a policy. Hello World already carries its schema, and importing a workbook also adds blocks for the new schemas to the start of a policy's workflow, so this step uses a second, empty draft policy instead.

Create the empty policy and download the instance's workbook template:

```bash
DRAFT=$(gdn policy create --name "Workbook practice" --description "A scratch policy for trying schema import" | jq -r '.id')
gdn schema template --out schemas.xlsx
```

Without `jq`, run the `gdn policy create` command without the pipe, then copy the `id` from its output into `DRAFT`.

In the workbook, each schema is one sheet. The section at the top names the schema and gives its description and type, and the table below it has one row per field. Guardian 3.8 names the table columns `Key`, `Description`, `Type`, `Required Field`, `Visibility`, `Parameter`, `Allow Multiple Answers`, `Test Value`, `Default Value` and `Suggest Value`, followed by optional columns. Older templates use some earlier names, such as `Field Type`, and workbooks with those names still import.

The allowed values for every enum field go in one shared `Enums` sheet under the headers `Enum Name`, `Loaded to IPFS` and `Value`, and an enum field's `Parameter` column gives its `Enum Name`. The full format, including the conditions the `Visibility` column accepts, is in [Managing Schemas with Excel](../guardian/workspace/schemas/import-and-export-excel-file-user-guide.md). To see a working example quickly, export an existing schema in the same format with `gdn schema export <schemaId> --out existing.xlsx`.

Before importing, preview the workbook to check for problems without changing anything on the instance:

```bash
gdn schema preview schemas.xlsx
```

The output lists the schemas Guardian found under `schemas` and every problem under `errors`. If any problem is an error rather than a warning, gdn exits with status 1 and prints the first one:

```
gdn: schemas.xlsx has 3 error(s). The first, in sheet 'Enums', row 1: "Enums" sheet is missing required header(s): "Enum Name".
  → every error is listed under `errors` in the output; fix them before `gdn schema import`
```

The template that Managed Guardian Service (Guardian 3.7.1) served on 4 December 2026 previews with these three errors because its `Enums` sheet uses older headers. While filling in the template, either give the `Enums` sheet the headers listed above or delete the example enum fields.

When the preview passes, import the workbook into the practice policy:

```bash
gdn schema import schemas.xlsx --policy "$DRAFT"
gdn schema list --policy "$DRAFT" --table
```

Schemas belong to a policy's topic, so `schema import` needs `--policy` (or `--topic`). Guardian gives every imported schema a new id, which `gdn schema list` shows.

## 5. Validate and start a dry run

Return to Hello World, validate it and start a dry run:

```bash
gdn policy validate "$POLICY"
gdn policy dry-run "$POLICY"
```

`policy validate` exits with status 1 and lists the errors if the policy is invalid. `policy dry-run` starts the policy without writing to Hedera and confirms that its status becomes `DRY-RUN`. If Guardian refuses to start the dry run, gdn exits with status 1 and prints Guardian's reasons. Running `policy dry-run` on a policy that is already in dry run changes nothing and exits with status 0.

## 6. Find the block to send a document to

A policy is a tree of workflow blocks, and the blocks that matter to a script carry a tag. `block map` lists every tag in one request:

```bash
gdn block map "$POLICY"
```

For Hello World, this returns:

```json
{
  "tutorial": "…",
  "container": "…",
  "grid": "…",
  "source": "…",
  "form": "…",
  "save": "…"
}
```

In Hello World, `form` accepts a project document, `save` stores it, and `grid` lists what has been stored.

## 7. Write the document

The `form` block expects a document that matches the policy's schema. To see which fields the schema has, find its id with `gdn schema list` and ask Guardian for a sample:

```bash
gdn schema list --policy "$POLICY" --table
gdn schema sample <schemaId>
```

The Hello World schema asks for a project name, a project type, a contact and some baseline data. Guardian fills in `policyId`, `ref`, `guardianVersion`, `type` and `@context` itself. Because a `form` block expects the body wrapped under a `document` key, put your fields there and save the JSON as `project.json`:

```json
{
  "document": {
    "projectName": "Pyrenees Sample Alpine Project",
    "projectType": "Biodiversity",
    "projectContact": "A. Developer",
    "baselineData": [123]
  },
  "ref": null
}
```

`projectType` must be one of the values listed in the schema. Run `gdn schema show <schemaId>` to print them.

## 8. Submit the document and read it back

```bash
gdn block send "$POLICY" form project.json
gdn policy documents "$POLICY" --table
gdn block show "$POLICY" grid
```

`block send` posts `project.json` to the block tagged `form`. If Guardian refuses the document, gdn exits with status 1 and prints Guardian's reason. `policy documents` lists the verifiable credentials the policy now holds, and `block show` reads the `grid` block as the policy's own screen would display it.

You can also save the current dry-run state as a savepoint so you can undo a later experiment:

```bash
gdn savepoint create "$POLICY" --name "after the first project"
gdn savepoint list "$POLICY"
```

To return the dry run to that point later, run `gdn savepoint restore "$POLICY" <savepointId>`.

## 9. Clean up

Take Hello World out of dry run, then delete both policies:

```bash
gdn policy draft "$POLICY"            # leave dry run
gdn policy delete "$POLICY" --yes     # delete Hello World
gdn policy delete "$DRAFT" --yes      # delete the workbook practice policy
```

Commands that delete, publish or discontinue refuse to run without `--yes`. `policy delete` waits for Guardian to finish deleting before it returns.

## Policies with roles

Hello World has no roles, so the Standard Registry submits everything itself. Most methodology policies assign each step to a specific role, such as a Project Proponent or a VVB. In dry run, virtual users stand in for those roles:

```bash
gdn policy lifecycle "$POLICY"               # the steps the policy expects, in order, and who takes each
gdn user create "$POLICY"                    # a new virtual user
gdn user list "$POLICY" --table
gdn user login "$POLICY" <did|username|id>   # act as that user
gdn user role "$POLICY" "Project Proponent"  # choose a role, named exactly as the policy names it
gdn block send "$POLICY" <tag> project.json  # now sent as the Project Proponent
```

Every dry run starts with one virtual user, `Administrator`, which is the Standard Registry itself. Run `gdn user login "$POLICY" Administrator` to switch back to it. Commands that read block state, such as `block show`, return results from the point of view of the active user.

## Where to go next

* The [command reference](command-reference.md) lists every command, including how to record a session and keep it as a test (`gdn record`, `gdn test`).
* [Guardian behaviours worth knowing](guardian-behaviours.md) explains what gdn handles for you, which matters as soon as you call the API another way.
* [Troubleshooting](troubleshooting.md) lists common errors.
* The [Guardian agent skills](../../skills/README.md) teach a coding agent to operate Guardian with gdn and to digitise a methodology with it.
