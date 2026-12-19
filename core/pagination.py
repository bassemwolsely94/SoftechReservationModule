"""
core/pagination.py — paging for the long operational lists that let the screen choose its page size.

DRF's stock PageNumberPagination (settings: PAGE_SIZE 50) ignores `?page_size=`. Several screens ask for
100–500 rows and then silently received 50, with nothing on screen saying more existed. A view opts in with
`pagination_class = ListPagination`: default 50 (as before), `?page_size=N` honoured up to 500. The global
default is deliberately not changed — only the lists that need it opt in.

Every ordering used with this paginator needs a unique last key (core/stable_ordering.py), or rows can
repeat or vanish between pages.
"""
from rest_framework.pagination import PageNumberPagination


class ListPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 500
