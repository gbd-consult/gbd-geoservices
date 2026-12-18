"""Suggestions while typing: names and category terms that start with the text.

A prefix, not the fuzzy search: a client asks on every keystroke, and the
fuzzy name search costs up to seconds on `de` for a short common word. The
prefix is one range scan of `btree (search_name text_pattern_ops)`; the text
is normalised the way the importer normalised `search_name`, so "Holtenauer
Str" finds "Holtenauer Straße"; `normalize` leaves only [a-z0-9 ], so no LIKE
wildcard reaches the pattern.

The whole name is the prefix: "Holt" finds "Holtenauer Straße", not
"Bäckerei Holtmann". A suggestion is then searched for with `/search`, or
flown to at its `center`.

Same-named objects of one category and one place path are one suggestion,
the most important of them: a town's five pieces of a Hauptstraße that the
import did not merge would otherwise fill the list. Then: inside the view
first, an exact name, importance, the shorter name.
"""

from __future__ import annotations

from search import shape
from search.rank import VIEW

#: Shorter normalised texts get no suggestions: every prefix match has to be
#: read to order them by importance, and "d" matches a tenth of the table.
MIN_CHARS = 3


def _inside(spatial: bool) -> str:
    if not spatial:
        return 'false'
    return f'(o.geom_center && {VIEW} AND ST_Contains({VIEW}, o.geom_center))'


def objects_sql(spatial: bool) -> str:
    """The suggested objects, in order. The columns and centre are read for
    the rows of the answer only, after the limit."""
    return f"""
    WITH hit AS MATERIALIZED (
        SELECT DISTINCT ON (o.search_name, o.category, o.id_places)
               o.id, o.search_name, o.importance, {_inside(spatial)} AS inside
        FROM {{objects}} o
        WHERE o.search_name LIKE %(q_prefix)s
        ORDER BY o.search_name, o.category, o.id_places, o.importance DESC NULLS LAST, o.id
    ), top AS MATERIALIZED (
        SELECT id, row_number() OVER (
                   ORDER BY inside DESC, search_name = %(q_name)s DESC,
                            importance DESC NULLS LAST, length(search_name), id) AS n
        FROM hit
        ORDER BY n
        LIMIT %(limit)s
    )
    SELECT {', '.join(shape.RESULT_COLUMNS)}, {shape.CENTER_EXPR} AS center
    FROM top JOIN {{objects}} o USING (id)
    ORDER BY top.n
    """


#: The category terms that start with the text, one per category, its
#: shortest term first. The table is a few thousand rows; no index needed.
TERMS_SQL = """
    SELECT DISTINCT ON (category) category, term
    FROM {terms}
    WHERE term LIKE %(q_term)s AND lang = %(lang)s
    ORDER BY category, length(term), term
"""
