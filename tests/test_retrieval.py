from pathlib import Path
from shutil import copytree

from langchain_core.embeddings import Embeddings

from travel_campaign.catalog import load_trip
from travel_campaign.retrieval import ContextRetriever

DATA = Path(__file__).resolve().parents[1] / 'data'


class RecordingEmbeddings(Embeddings):
    builds = 0

    def embed_documents(self, texts):
        self.builds += 1
        return [[1.0, 0.0] if 'Guided' in text else [0.0, 1.0] for text in texts]

    def embed_query(self, text):
        return [1.0, 0.0]


def test_itinerary_query_excludes_other_trip(tmp_path):
    trip = load_trip(DATA, 'japan-spring-missing-price')
    context = ContextRetriever(DATA, tmp_path, RecordingEmbeddings(), 'fake').retrieve(trip)
    assert {passage.kind for passage in context} == {'itinerary', 'brand', 'example'}
    assert {passage.trip_id for passage in context if passage.kind == 'itinerary'} == {trip.trip_id}


def test_index_reuses_embeddings_until_corpus_changes(tmp_path):
    root = tmp_path / 'data'
    copytree(DATA / 'trips', root / 'trips')
    copytree(DATA / 'context', root / 'context')
    embeddings = RecordingEmbeddings()
    trip = load_trip(root, 'japan-spring')
    for _ in range(2):
        ContextRetriever(root, tmp_path / 'cache', embeddings, 'fake').retrieve(trip)
    assert embeddings.builds == 1
    path = root / 'context' / 'brand-guidelines.md'
    path.write_text('## Updated\nUse a warm tone.', encoding='utf-8')
    ContextRetriever(root, tmp_path / 'cache', embeddings, 'fake').retrieve(trip)
    assert embeddings.builds == 2
