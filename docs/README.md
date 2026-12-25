# themer's docs

New here? Start with the [README](../README.md), then [usage.md](usage.md).

| | page | what's in it |
|---|---|---|
| **Using it** | [usage.md](usage.md) | install, apply, switch, remove, your own layer, repairs |
| | [themer-ui.md](themer-ui.md) | the full-screen view: keys, marks and states |
| | [commands.md](commands.md) | every command |
| | [areas.md](areas.md) | each area: what it does and what you can choose |
| | [extensions.md](extensions.md) | extensions: yours, the profile's, and where they disagree |
| **Making a look** | [profile-format.md](profile-format.md) | every folder and every key of a profile |
| **How it works** | [architecture.md](architecture.md) | the parts of themer and how they fit |
| | [engine.md](engine.md) | step by step: loading, planning, applying, undoing |
| | [design-decisions.md](design-decisions.md) | why it works the way it does |
| | [testing.md](testing.md) | the tests, the sandbox, the screenshots |
| **What's next** | [roadmap.md](roadmap.md) | done, next, and not now |
| | [changes-at-login.md](changes-at-login.md) | a bigger idea that was tried and taken back |

## Words themer uses

| word | means |
|---|---|
| **profile** | a folder with a `theme.toml`: one complete look |
| **area** | one part of the desktop (Shell, Icons, Fonts …), handled by one module |
| **item** | one thing in an area you can see and switch: an extension, a pack, a settings file |
| **pick** | an item where GNOME uses exactly one (a shell theme, a pointer): `(•)` |
| **overlay** | your layer on top of a profile, with your choices; outside the profile |
| **ledger** | themer's record of everything it changed and what was there before. The diagrams just say "record" |
| **released** | something you changed yourself, which themer now leaves alone |
| **reclaim** | handing a released thing back to the profile |

## Reading the diagrams

A diagram shows one idea in a few boxes. The details are in the text below it.
([why](design-decisions.md#diagrams-show-the-idea-text-has-the-details)) The colours mean the same everywhere:

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart LR
    A["The profile"]:::src ~~~ B["You, and<br/>your choices"]:::you ~~~ C["themer<br/>at work"]:::eng ~~~ D["themer's<br/>record"]:::rec
    E["Your<br/>desktop"]:::desk ~~~ F["Nothing<br/>happens"]:::ask ~~~ G["Something<br/>went wrong"]:::bad
    classDef src fill:#bfdbfe,stroke:#1d4ed8,color:#172554
    classDef you fill:#ddd6fe,stroke:#6d28d9,color:#2e1065
    classDef eng fill:#a5f3fc,stroke:#0e7490,color:#083344
    classDef rec fill:#fde68a,stroke:#b45309,color:#451a03
    classDef desk fill:#bbf7d0,stroke:#15803d,color:#052e16
    classDef ask fill:#e2e8f0,stroke:#475569,color:#0f172a
    classDef bad fill:#fecaca,stroke:#b91c1c,color:#450a0a
```

Where a diagram is about an order, such as icon packs or layers, it uses shades of one colour: the deeper, the more
it wins.
