# Commands

Every command, in three groups. What they're for, task by task, is in [usage.md](usage.md).
`themer <command> --help` lists a command's options.

## Everyday

| command | does |
|---|---|
| `themer apply [profile]` | apply a profile, switch to it, or refresh the current one (`--dry-run`, `-y`, `--allow-scripts`, `--offline`) |
| `themer remove [profile]` | undo everything the applied profile changed; naming a profile checks it's the applied one (`--dry-run`) |
| `themer status` | what's applied, and a quick health count |
| `themer ui [profile]` | the full-screen view: switch profiles, browse, switch off, pick, apply |
| `themer doctor` | a full health report (`--all`, `--fix`, `--online`, `--json`) |

## Choosing within a profile

| command | does |
|---|---|
| `themer show [area \| item]` | every area and item as text (`--json`) |
| `themer disable \| enable <key>…` | switch items or areas off / on; `enable` also adds an installed extension (`--apply`) |
| `themer pick <what> [name]` | the one in use: `shell`, `cursor`, `icons/<pack>`, `wallpaper`, `sounds`, `sounds/<event>`, `fonts/<role>`; `yours` leaves yours (`--apply`) |
| `themer shortcuts [set \| reset]` | the keys that open what the profile brings, and what else uses them; change them (`--apply`) |
| `themer cities [add \| remove \| order]` | the cities the weather shows (`--apply`) |
| `themer icons which \| prefer \| order` | which pack an icon comes from; take one from another pack; the packs' order |
| `themer fonts which \| order` | what fontconfig really gives for each role; the fallback order |
| `themer resolve [uuid choice]` | the extension conflicts to decide (`--forget`, `--apply`) |
| `themer reclaim [ids]` | hand settings you changed back to the profile |

## Profiles and upkeep

| command | does |
|---|---|
| `themer list` | profiles themer can find |
| `themer add <source>` | fetch a profile (git, archive, URL) without applying it, or add a folder of profiles |
| `themer path list \| add \| remove` | the folders themer searches |
| `themer new <id>` | start a profile from a template |
| `themer lock [profile]` | pin extension versions and download hashes in `themer.lock` |
| `themer update [uuids]` | move extensions to their newest releases, then re-apply |
| `themer watch enable \| disable` | remove the theme automatically if its folder is deleted |
| `themer self-uninstall [--purge]` | remove the profile, then themer itself |

## Naming a profile

Every command that takes a profile accepts an id, a folder, a folder of profiles, an
archive, or a download or git URL, from any folder. Folders are used where they
are; archives and repositories are copied into themer's own profiles folder.
→ [Name it however you have it](usage.md#name-it-however-you-have-it)
