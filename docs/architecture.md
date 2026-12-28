# Travel Campaign Agent architecture

The app turns an approved trip brief into five Instagram carousel slides, an Instagram caption, a WhatsApp message, and a 1080 × 1350 PNG flyer. Streamlit handles the coordinator’s decisions. LangGraph owns the campaign workflow, and SQLite lets a coordinator reopen a paused campaign by ID after a restart. For setup and launch, see the [README](../README.md).

## High-level architecture

```mermaid
flowchart LR
    Coordinator[Travel content coordinator]
    OpenAI[OpenAI API]

    subgraph Local[Local machine]
        UI[Streamlit app]
        Service[Campaign service]
        Graph[LangGraph workflow]
        Catalog[Approved trip catalog]
        Retrieval[LangChain retriever]
        Models[Draft and review calls]
        Renderer[Pillow flyer renderer]
        Checkpoints[(SQLite checkpoints)]
        Index[(Local vector index)]
        Files[Itinerary, brand guidance, and campaign examples]
        Assets[Bundled photo and font]
    end

    Coordinator -->|Generate, reopen, or decide| UI
    UI -->|Start, read, resume, or export| Service
    UI -->|Preview and approved downloads| Coordinator
    Service -->|Load brief by exact ID| Catalog
    Service -->|Campaign ID and action| Graph
    Graph <-->|Campaign state| Checkpoints
    Graph --> Retrieval
    Graph --> Models
    Graph --> Renderer
    Files --> Retrieval
    Retrieval <-->|Load or rebuild| Index
    Retrieval <-->|Embeddings| OpenAI
    Models <-->|Structured copy and review| OpenAI
    Assets --> Renderer
```

The OpenAI calls receive the text needed for embeddings, drafting, and review. The flyer is rendered locally from bundled assets. Campaign checkpoints live in `.local/campaigns.sqlite` and the vector index lives in `.local/retrieval/`. The API key and model settings are loaded from `.env` at the app entry point. See [.env.example](../.env.example) for the available settings.

## Low-level workflow

The node names in the diagram match [workflow.py](../travel_campaign/workflow.py). The campaign service snapshots the trip before invoking the graph. Each new draft increments the version and clears the previous preview and approval. A retry of a failed operation keeps its current version and completed inputs.

```mermaid
flowchart TD
    Start[Start campaign with approved brief snapshot] --> Entry{enter}
    Entry -->|Price missing| Price[wait_for_price]
    Entry -->|Brief has price| Retrieve[retrieve]
    Price -->|Supply approved price or omit it| Retrieve
    Retrieve --> Prepare[prepare_draft]
    Prepare --> Draft[draft]
    Draft -->|Structured draft| Resolve[resolve]
    Resolve -->|References validated| Review[review]
    Review -->|Pass| Render[render]
    Render -->|PNG ready| Approval[wait_for_approval]
    Approval -->|Approve this version| Approved[Approved version can be exported]
    Approval -->|Request changes| Prepare
    Approved -->|Request changes| Prepare

    Draft -->|Invalid draft structure| Findings{Revision available?}
    Resolve -->|Invalid references or copy| Findings
    Review -->|Review findings| Findings
    Findings -->|First failure in this cycle| Prepare
    Findings -->|Issues remain| Feedback[wait_for_feedback]
    Feedback -->|Coordinator feedback starts a new cycle| Prepare
    Render -->|Text does not fit or has unsupported characters| Layout[wait_for_layout_feedback]
    Layout -->|Coordinator requests changes| Prepare

    Retrieve -.->|Operation fails| Retry[wait_for_retry]
    Draft -.->|Operation fails| Retry
    Review -.->|Operation fails| Retry
    Render -.->|Operation fails| Retry
    Retry -->|Manual retry| Saved[Resume the recorded failed node]
```

Retrieval, drafting, review, and rendering retry a transient failure once before waiting for the coordinator. A non-transient failure goes directly to the retry pause. Copy findings follow the revision branch. The first failed check in a review cycle triggers an automatic revision. If the revised draft still has findings, the graph waits for coordinator feedback.

### How facts and versions stay consistent

- **Approved facts.** [catalog.py](../travel_campaign/catalog.py) loads the selected JSON brief by ID. The checkpoint holds that snapshot and records whether pricing came from the brief, the coordinator, or an omission decision.
- **Writing context.** [retrieval.py](../travel_campaign/retrieval.py) indexes the itinerary highlights and writing guidance. It filters itinerary search by the selected trip ID. Retrieved writing guidance and past offers help shape the copy. The saved brief and effective price are the sources for campaign facts.
- **Grounded copy.** [copy.py](../travel_campaign/copy.py) resolves references such as `{{dates}}`, `{{price}}`, and `{{highlight:kyoto-walking-tour}}` against approved data and keeps source IDs by field. [models.py](../travel_campaign/models.py) runs a separate review call on the resolved text and the fixed flyer facts.
- **Flyer and exports.** [flyer.py](../travel_campaign/flyer.py) formats dates, pricing, and the call to action directly from approved values. [service.py](../travel_campaign/service.py) checks the review, render, and approval versions against the current checkpoint. Download clicks repeat this check before returning the Markdown or PNG bytes.
- **Saved decisions.** The campaign ID is also the LangGraph thread ID. A coordinator action includes the version and, when paused, the active interrupt ID. The service checks both before resuming, so double submits and decisions from older tabs are rejected.

## Sequence from a price pause to download

This example reopens the missing-price campaign after a restart, omits pricing, and approves the first draft that passes review.

```mermaid
sequenceDiagram
    actor C as Coordinator
    participant UI as Streamlit
    participant S as Campaign service
    participant G as LangGraph
    participant DB as SQLite
    participant AI as OpenAI

    C->>UI: Generate using the missing-price brief
    UI->>S: Start with the selected trip ID
    S->>G: Invoke with a new campaign ID and brief snapshot
    G->>DB: Checkpoint the price decision pause
    G-->>S: Pending price interrupt
    S-->>UI: Show the decision form and campaign ID

    opt App restarts before the decision
        C->>UI: Reopen by campaign ID
        UI->>S: Read campaign
        S->>G: Get thread state
        G->>DB: Read saved checkpoint
        DB-->>G: Restore the brief and pending decision
        G-->>S: Return campaign state
        S-->>UI: Show the same decision form
    end

    C->>UI: Omit price
    UI->>S: Submit decision with version and interrupt ID
    S->>S: Validate the version and interrupt ID
    S->>G: Resume the price pause
    G->>DB: Save the pricing omission
    G->>AI: Embed retrieval queries and index data as needed
    AI-->>G: Embeddings
    G->>AI: Draft with retrieved context and approved facts
    AI-->>G: Structured draft
    G->>G: Resolve references and check the copy
    G->>AI: Review visible claims and flyer facts
    AI-->>G: Review passes
    G->>G: Render the flyer with Pillow
    G->>DB: Checkpoint the preview and approval pause
    G-->>S: Current version awaits approval
    S-->>UI: Preview copy, flyer, and sources

    C->>UI: Approve the previewed version
    UI->>S: Submit approval
    S->>G: Resume the approval pause
    G->>DB: Save approved version
    G-->>S: Campaign approved
    S-->>UI: Enable downloads
    C->>UI: Click a download
    UI->>S: Export the requested version
    S->>G: Read current checkpoint
    G-->>S: Return the latest state
    S->>S: Verify review, render, and approval versions
    S-->>UI: Return approved bytes
    UI-->>C: Download Markdown or PNG
```

## Where to start in the code

| To understand | Start here |
| --- | --- |
| App entry point, screens, and live service wiring | [streamlit_app.py](../streamlit_app.py) and [settings.py](../travel_campaign/settings.py) |
| Campaign IDs, checkpoint lifetime, and approved exports | [service.py](../travel_campaign/service.py) and [test_workflow.py](../tests/test_workflow.py) |
| Price, review, retry, and approval routing | [workflow.py](../travel_campaign/workflow.py) |
| Trip examples and writing context | [Trip briefs](../data/trips), [writing guidance](../data/context/brand-guidelines.md), and [archive examples](../data/context/past-campaigns.md) |
| Retrieval isolation and index refresh | [retrieval.py](../travel_campaign/retrieval.py) and [test_retrieval.py](../tests/test_retrieval.py) |
| Prompts, structured fields, and approved fact references | [models.py](../travel_campaign/models.py), [copy.py](../travel_campaign/copy.py), and [test_copy.py](../tests/test_copy.py) |
| Flyer dimensions, typography, and overflow handling | [flyer.py](../travel_campaign/flyer.py) and [test_flyer.py](../tests/test_flyer.py) |

For a new itinerary, add a JSON brief under `data/trips/` and a JPEG named after its `trip_id` under `data/assets/`. A brief ID ending in `-missing-price` shares the photo of the base trip.
