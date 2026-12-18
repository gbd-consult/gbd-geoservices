"""Suggestions while typing (`/search/suggest`).

What it can get wrong silently: a prefix the importer normalised one way
and the query another finds nothing ("Straße" against "Str"), the same
street of one town fills the list, and a short prefix reads a tenth of the
table on every keystroke. Each test below pins one of those.
"""

from __future__ import annotations

import pytest

from search import api
from search.request import RequestError, parse_suggest


def suggest(text, **kw):
    return api.suggest(parse_suggest({'text': text, **kw}))


def names(body):
    return [f['properties']['name'] for f in body['results']['features']]


# --- validation (no database) --------------------------------------------

@pytest.mark.parametrize('body, fragment', [
    ({}, 'text is required'),
    ({'text': 'vaduz', 'mode': 'name'}, 'not in the suggestions'),
    ({'text': 'vaduz', 'categories': ['x']}, 'not in the suggestions'),
    ({'text': 'vaduz', 'limit': 21}, 'limit must be between'),
    ({'text': 'x' * 201}, 'at most 200'),
])
def test_a_bad_body_is_refused_naming_the_field(body, fragment):
    with pytest.raises(RequestError, match=fragment):
        parse_suggest(body)


def test_a_short_text_gets_nothing_without_asking_the_database(monkeypatch):
    monkeypatch.setattr(api, '_connect', lambda: pytest.fail('queried'))
    # "Ö!" normalises to "oe", two letters.
    assert suggest('Ö!') == {'categories': [], 'results': {'type': 'FeatureCollection',
                                                          'features': []}}


# --- against li ------------------------------------------------------------

@pytest.mark.usefixtures('small')
def test_a_prefix_finds_the_name_normalised_like_the_importer():
    assert 'Vaduz' in names(suggest('VADU'))
    # Typed "Str", stored "Strasse": both expand to "strasse".
    assert 'Rheinstrasse' in names(suggest('Rheinstr.', limit=20))


@pytest.mark.usefixtures('small')
def test_an_exact_name_comes_first():
    assert names(suggest('vaduz'))[0] == 'Vaduz'


@pytest.mark.usefixtures('small')
def test_one_name_category_and_place_is_one_suggestion():
    features = suggest('vadu', limit=20)['results']['features']
    keys = [(f['properties']['name'], f['properties']['category'],
             tuple(p['id'] for p in f['properties']['places'])) for f in features]
    assert len(keys) == len(set(keys))


@pytest.mark.usefixtures('small')
def test_a_category_term_is_suggested_once_in_the_requests_language():
    categories = suggest('restaura')['categories']
    assert [c['name'] for c in categories].count('Restaurant') == 1
    assert any(c['id'] == categories[0]['id'] for c in suggest('restaura', lang='en')['categories'])


@pytest.mark.usefixtures('small')
def test_the_prefix_is_a_range_scan_of_the_name_index():
    from lib import text
    from search import suggest as suggest_mode
    q = text.expand_street('vadu')
    with api._connect() as conn:
        conn.execute('SET LOCAL enable_seqscan = off')
        plan = '\n'.join(row['QUERY PLAN'] for row in conn.execute(
            api._statement('EXPLAIN ' + suggest_mode.objects_sql(False)),
            {'q_name': q, 'q_prefix': q + '%', 'limit': 8}))
    assert "~>=~ 'vadu'" in plan
