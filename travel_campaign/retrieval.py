import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore

from travel_campaign.catalog import TripBrief, list_trips


@dataclass(frozen=True)
class Passage:
    kind: Literal['itinerary', 'brand', 'example']
    source_id: str
    text: str
    trip_id: str | None = None


def _documents(root: Path) -> list[Document]:
    documents = [
        Document(page_content=fact.text, metadata={
            'kind': 'itinerary', 'trip_id': trip.trip_id, 'source_id': fact.id,
        })
        for trip in list_trips(root) for fact in trip.highlights
    ]
    for kind, filename in (('brand', 'brand-guidelines.md'), ('example', 'past-campaigns.md')):
        text = (root / 'context' / filename).read_text(encoding='utf-8')
        sections = [section.strip() for section in re.split(r'(?m)(?=^#{1,6} )', text) if section.strip()]
        documents.extend(
            Document(page_content=section, metadata={
                'kind': kind, 'source_id': f'{filename}#{index}',
            })
            for index, section in enumerate(sections, start=1)
        )
    return documents


class ContextRetriever:
    def __init__(self, data_dir: Path, cache_dir: Path, embeddings: Embeddings, embedding_model: str):
        self.data_dir = data_dir
        self.cache_dir = cache_dir
        self.embeddings = embeddings
        self.embedding_model = embedding_model

    def _load_index(self) -> InMemoryVectorStore:
        documents = _documents(self.data_dir)
        index_inputs = [1, self.embedding_model, [doc.model_dump() for doc in documents]]
        digest = hashlib.sha256(json.dumps(index_inputs, sort_keys=True).encode()).hexdigest()
        target = self.cache_dir / f'{digest}.json'
        if target.is_file():
            try:
                return InMemoryVectorStore.load(str(target), self.embeddings)
            except (ValueError, TypeError, KeyError):
                pass

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        store = InMemoryVectorStore(self.embeddings)
        store.add_documents(documents)
        with NamedTemporaryFile(dir=self.cache_dir, delete=False) as file:
            temporary = Path(file.name)
        try:
            store.dump(str(temporary))
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return store

    def retrieve(self, brief: TripBrief) -> tuple[Passage, ...]:
        store = self._load_index()
        itinerary_query = f'{brief.title}. ' + '. '.join(fact.text for fact in brief.highlights)
        guidance_query = f'Instagram carousel and WhatsApp flyer and message for {brief.audience}'
        itinerary = store.similarity_search(
            itinerary_query, k=3,
            filter=lambda doc: doc.metadata.get('trip_id') == brief.trip_id
            and doc.metadata['kind'] == 'itinerary',
        )
        guidance_vector = self.embeddings.embed_query(guidance_query)
        brand = store.similarity_search_by_vector(
            guidance_vector, k=2, filter=lambda doc: doc.metadata['kind'] == 'brand',
        )
        examples = store.similarity_search_by_vector(
            guidance_vector, k=2, filter=lambda doc: doc.metadata['kind'] == 'example',
        )
        return tuple(Passage(text=doc.page_content, **doc.metadata) for doc in (*itinerary, *brand, *examples))
