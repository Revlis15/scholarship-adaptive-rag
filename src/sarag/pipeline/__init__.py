"""Configurable RAG pipeline layer (GCP foundation).

Every replaceable step (chunking, embedding, retrieval, reranking, query processing, context,
generation) is chosen by a versioned ``PipelineConfig`` whose hash identifies an experiment.
This layer sits beside the V3.2 contract core in ``sarag.domain``: it reuses the core's ports
and adapters (parsers, ``EmbeddingPort``, ``LLMPort``, tokenizer) and does not change them.
"""
