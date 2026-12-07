"""The name mode: a name, optionally narrowed to a list of categories.

`plan` is the name mode itself: the query, normalised the way the importer
normalised `search_name` (case, umlauts, "Str."), compared by equality --
one btree probe. No similarity, no fragments, no phonetic codes.

`fuzzy_plan` is the fuzzy name search -- exact words first, then words that
sound alike, then typos and an unfinished last word -- for the name mode's
fallback when the exact name finds nothing (`api._fuzzy`) and the phrase
rules that use it (`name LIKE`). The fuzzy work runs on the distinct words
(`osm_search_word`), a fraction of the names; the names are then found by
the words chosen, through the GIN of `words`. There `categories &&
ARRAY[...]` narrows the *candidates* rather than filtering the scored set:
it is a GIN index lookup, so Postgres can BitmapAnd it with the word probes.

A request with categories and no text is the category browse, in both.
"""

from __future__ import annotations

from lib import text
from search import rank

#: The category narrowing, as a candidate probe. `&&` (overlap) rather than
#: `@>` (contains): the caller sends a list meaning "any of these", and
#: parents work without a tree walk because the importer stored every
#: ancestor on the row.
CATEGORY_PROBE = 'o.categories && %(q_categories)s'


#: The name mode's one text probe.
EXACT_PROBE = 'o.search_name = %(q_name)s'


def plan(req) -> rank.Plan:
    """Plan the name mode: the normalised name, exactly."""
    q_name = text.expand_street(req.text)
    categories = list(req.categories)
    probes = [EXACT_PROBE] if q_name else []
    if categories and probes:
        probes = [f'{EXACT_PROBE} AND {CATEGORY_PROBE}']
    elif categories:
        probes = [CATEGORY_PROBE]
    return rank.Plan(
        probes=tuple(probes),
        score=f'1.0 + {rank.inside_view_term(req.spatial)}',
        params={'q_name': q_name, 'q_categories': categories},
    )


#: What a query word costs by how it matched a word of a name, cheapest
#: first. 0 is tier 1, 1 tier 2, the rest tier 3 (`MATCH`). An unfinished
#: last word costs what one typo does: dearer, "flensb" put "Flens' Kneipe"
#: (a letter too many) ahead of Flensburg on de_sh.
EXACT, SOUND, ONE_TYPO, TWO_TYPOS = range(4)
PREFIX = ONE_TYPO

#: The candidate words of the query's words: per query word `i` (0 the whole
#: query joined, for a compound split differently), the words of
#: `osm_search_word` it matches and at what cost, the cheapest
#: `candidates_per_word` of them. Every branch is an index lookup:
#: equality on the word or its code (btree), the query's own typo variants
#: as words, the deletion table for the words the query is a typo of, the
#: trigram GIN for two typos, and a range on the "C"-collated word for a
#: prefix. Handed on in the default collation, so that `&&` against
#: `osm_search_object.words` matches that column's GIN.
CANDIDATES_CTES = (
    """fz_query AS MATERIALIZED (
        SELECT * FROM unnest(%(fz_i)s::int[], %(fz_word)s::text[], %(fz_phon)s::text[],
                             %(fz_sound)s::int[], %(fz_two)s::bool[], %(fz_prefix)s::bool[])
                      AS q(i, word, phon, sound, two, prefix)
    )""",
    f"""fz_found AS (
        SELECT q.i, w.word, {EXACT} AS cost
        FROM fz_query q JOIN {{search_words}} w ON w.word = q.word
        UNION ALL
        SELECT q.i, w.word, {SOUND}
        FROM fz_query q JOIN {{search_words}} w ON w.phon = q.phon
        WHERE q.phon <> '' AND levenshtein_less_equal(w.word, q.word, q.sound) <= q.sound
        UNION ALL
        SELECT e.i, w.word, {ONE_TYPO}
        FROM unnest(%(fz_e_i)s::int[], %(fz_e_word)s::text[]) AS e(i, word)
        JOIN {{search_words}} w ON w.word = e.word
        UNION ALL
        SELECT v.i, d.word, {ONE_TYPO}
        FROM unnest(%(fz_v_i)s::int[], %(fz_v_variant)s::text[], %(fz_v_pos)s::int[])
             AS v(i, variant, pos)
        JOIN {{search_word_deletions}} d
          ON d.variant = v.variant AND (v.pos = 0 OR d.pos = v.pos)
        UNION ALL
        SELECT q.i, w.word, {TWO_TYPOS}
        FROM fz_query q JOIN {{search_words}} w ON w.word %% q.word
        WHERE q.two AND levenshtein_less_equal(w.word, q.word, 2) <= 2
        UNION ALL
        SELECT q.i, w.word, {PREFIX}
        FROM fz_query q JOIN {{search_words}} w ON w.word >= q.word AND w.word < q.word || '~'
        WHERE q.prefix
    )""",
    # `dist`, the letters between the candidate and what was typed, orders
    # within a cost: "brunenwge" sounds like "brunnenweg" (3 letters off) and
    # "brannenweg" (4) alike. Of an unfinished last word only the letters
    # typed count, or "flensb" would hold Flensburg's missing ones against it.
    """fz_cand AS MATERIALIZED (
        SELECT i, word COLLATE "default" AS word, cost, dist FROM (
            SELECT b.i, b.word, b.cost, b.dist,
                   row_number() OVER (PARTITION BY b.i
                                      ORDER BY b.cost, b.dist, w.n DESC, b.word) AS r
            FROM (SELECT f.i, f.word, min(f.cost) AS cost,
                         CASE WHEN q.prefix
                              THEN LEAST(levenshtein(f.word, q.word),
                                         levenshtein(left(f.word, length(q.word)), q.word))
                              ELSE levenshtein(f.word, q.word) END AS dist
                  FROM fz_found f JOIN fz_query q ON q.i = f.i
                  GROUP BY f.i, f.word, q.word, q.prefix) b
            JOIN {search_words} w ON w.word = b.word
        ) ranked
        WHERE r <= %(fz_limit)s
    )""",
)

#: A name's words, without the joined one `text.name_words` adds to two or more.
NAME_WORDS = ('(cardinality(o.words) - CASE WHEN cardinality(o.words) > 1 THEN 1 ELSE 0 END)')

#: The row's `match`: its best reading -- every word of the query, or the
#: query joined -- in the tier of that reading's worst word (3 tiers: the
#: cost capped at ONE_TYPO), less the penalty for the costs, the letters
#: off, and the words of the name the query does not account for. 0 for a
#: row no reading fits, which `min_score` drops.
MATCH = f"""COALESCE((
        SELECT max(%(w_tier)s::real * (3 - LEAST(r.cost, {ONE_TYPO}))
                   - LEAST(%(w_penalty_cap)s::real,
                           %(w_cost)s::real * r.total
                           + %(w_letter)s::real * r.dist
                           + %(w_extra_word)s::real * GREATEST(0, {NAME_WORDS} - r.matched)))
        FROM (
            SELECT max(m.cost) AS cost, sum(m.cost) AS total, sum(m.dist) AS dist,
                   count(*) AS matched
            FROM (SELECT c.i, c.i = 0 AS joined, min(c.cost) AS cost, min(c.dist) AS dist
                  FROM fz_cand c WHERE c.word = ANY(o.words) GROUP BY c.i) m
            GROUP BY m.joined
            HAVING count(*) = CASE WHEN m.joined THEN 1 ELSE %(fz_n)s END
        ) r
    ), 0.0)"""


def query_words(value: str | None, w: rank.Fuzzy) -> dict:
    """The fuzzy search's parameters for a query: its words, their codes, and
    the variants one typo away.

    For each word of `min_typo_word` letters or more: each deletion and each
    swap of two neighbours is a word the user may have meant with a letter
    too many or two letters swapped (`fz_e_*`); the word itself is a deletion
    of the words it lacks a letter of, and its deletion at a position the
    same deletion of the words with another letter there (`fz_v_*`, against
    `osm_search_word_deletion`, position 0 for any).
    """
    words = text.name_words(value)
    split = words[:-1] if len(words) > 1 else words
    entries = [(i, word) for i, word in enumerate(split, 1)]
    if len(words) > 1:
        entries.append((0, words[-1]))

    params: dict = {key: [] for key in (
        'fz_i', 'fz_word', 'fz_phon', 'fz_sound', 'fz_two', 'fz_prefix',
        'fz_e_i', 'fz_e_word', 'fz_v_i', 'fz_v_variant', 'fz_v_pos')}
    for i, word in entries:
        params['fz_i'].append(i)
        params['fz_word'].append(word)
        params['fz_phon'].append(
            text.phonetic(word) if len(word) >= text.MIN_PHONETIC_WORD else '')
        params['fz_sound'].append(int(len(word) * w.sound_max_distance))
        params['fz_two'].append(len(word) >= w.two_typos_from)
        # The last word may be unfinished, and so may the whole joined.
        params['fz_prefix'].append(i in (0, len(split)) and len(word) >= w.min_prefix)
        if len(word) < w.min_typo_word:
            continue
        variants = {word[:p] + word[p + 1:] for p in range(len(word))}
        variants |= {word[:p] + word[p + 1] + word[p] + word[p + 2:]
                     for p in range(len(word) - 1)} - {word}
        for variant in sorted(variants):
            params['fz_e_i'].append(i)
            params['fz_e_word'].append(variant)
        for pos in range(len(word) + 1):
            params['fz_v_i'].append(i)
            params['fz_v_variant'].append(word[:pos - 1] + word[pos:] if pos else word)
            params['fz_v_pos'].append(pos)
    params['fz_n'] = len(split)
    return params


def fuzzy_plan(req) -> rank.Plan:
    """Plan the fuzzy name search: exact words, then words that sound alike,
    then typos.

    Each word of the query is looked up in `osm_search_word` (`CANDIDATES_CTES`),
    and a name is a candidate when it holds a candidate of every word -- one
    GIN probe on `words` per query word, ANDed -- or one of the query joined.
    Its tier is that of its worst-matched word: "Bäckerei Meier" for
    "Bäckerei Maier" sounds alike, not exact. `MATCH` puts the tiers
    `ranking.fuzzy.tier_weight` apart, more than importance can add, so they
    come out in order whatever else is added.

    The probes go against the name only: the city in `search_text` would
    match every row in it.
    """
    w = rank.weights().fuzzy
    params = query_words(req.text, w)
    params['fz_limit'] = w.candidates_per_word
    categories = list(req.categories)
    params['q_categories'] = categories

    probes: list[str] = []
    if params['fz_n']:
        probes.append(' AND '.join(
            f'o.words && ARRAY(SELECT word FROM fz_cand WHERE i = {i})'
            for i in range(1, params['fz_n'] + 1)))
        if params['fz_n'] > 1:
            probes.append('o.words && ARRAY(SELECT word FROM fz_cand WHERE i = 0)')

    if categories and probes:
        # ANDed into every text probe rather than added as a branch of its
        # own: as a branch it would *widen* the candidate set to every
        # object in the category, which for `amenity` is most of the table.
        probes = [f'({probe}) AND {CATEGORY_PROBE}' for probe in probes]
    elif categories:
        # The category browse: no text to probe with, so the category is
        # the probe.
        probes = [CATEGORY_PROBE]

    if not params['fz_n']:
        # A browse has nothing to compare text against; the ranking is
        # importance and, if the request gave a point, distance.
        return rank.Plan(probes=tuple(probes), params=params,
                         score=f'1.0 + {rank.inside_view_term(req.spatial)}')
    return rank.Plan(probes=tuple(probes), params=params, ctes=CANDIDATES_CTES,
                     score=f'{MATCH} + {rank.inside_view_term(req.spatial)}')
