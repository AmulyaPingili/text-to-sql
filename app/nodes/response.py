"""
response.py — Terminal node: logs the completed query and returns state unchanged.
"""

from app.query_logger import log_query
from app.state import GraphState


def response_node(state: GraphState) -> GraphState:
    log_query(state)
    return state
