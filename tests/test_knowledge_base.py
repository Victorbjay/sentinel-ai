from app.services.knowledge_base import load_seed_facts

REQUIRED_KEYS = {"topic", "claim_summary", "official_fact", "official_source"}


def test_seed_facts_load_from_both_sources():
    facts = load_seed_facts()
    assert len(facts) == 40
    assert sum(1 for f in facts if f["topic"].startswith("Voter FAQ:")) == 20


def test_seed_facts_have_required_fields():
    for fact in load_seed_facts():
        assert REQUIRED_KEYS <= fact.keys()
        assert all(fact[k].strip() for k in REQUIRED_KEYS)


def test_seed_facts_are_unique_by_topic_and_summary():
    keys = [(f["topic"], f["claim_summary"]) for f in load_seed_facts()]
    assert len(keys) == len(set(keys))
