# How to Build a RAG Chatbot With Your Company Documents

Enterprise chatbots that actually answer questions from internal documents have been a holy grail for years. Early attempts failed because LLMs hallucinate or lack access to proprietary data. Retrieval Augmented Generation (RAG) solves this. Instead of fine-tuning or retraining, RAG retrieves relevant chunks from your document store at query time and feeds them as context to the LLM. The result: accurate, grounded answers from your own knowledge base.

This is not theoretical. Companies using RAG report up to 40% reduction in support ticket volume and 60% faster onboarding for new hires (Gartner, 2024). Here’s how to build one, step by step.

## What You’ll Need

- **Document store**: PDFs, Word docs, Notion pages, Confluence, SharePoint, or any text-based files.
- **Embedding model**: `text-embedding-3-small` (OpenAI), `BAAI/bge-base-en-v1.5` (open-source), or `Cohere embed-english-v3.0`.
- **Vector database**: Pinecone, Weaviate, Qdrant, or pgvector (PostgreSQL extension).
- **LLM**: GPT-4o, Claude 3.5 Sonnet, or Llama 3.1 70B (self-hosted).
- **Orchestration**: LangChain, LlamaIndex, or custom Python.

## Step 1: Ingest and Chunk Your Documents

Raw documents are too large for retrieval. Split them into chunks of 256–512 tokens. Overlap chunks by 10–20% to avoid cutting off context mid-sentence.

**Tool**: `langchain.text_splitter.RecursiveCharacterTextSplitter`

```python
from langchain.text_splitter import RecursiveCharacterTextSplitter

splitter = RecursiveCharacterTextSplitter(
    chunk_size=512,
    chunk_overlap=64,
    separators=["\n\n", "\n", " ", ""]
)
chunks = splitter.split_documents(documents)
```

**Why 512 tokens?** Benchmarks show that chunk sizes between 256 and 512 tokens yield the best balance between retrieval precision and answer completeness (source: Pinecone, 2024). Larger chunks dilute relevance; smaller chunks lose context.

## Step 2: Generate Embeddings

Convert each chunk into a vector (embedding) that captures its semantic meaning. Use a model that matches your language and domain.

**OpenAI (paid, high quality)**:
```python
from openai import OpenAI
client = OpenAI()
embeddings = client.embeddings.create(
    input=[chunk.page_content for chunk in chunks],
    model="text-embedding-3-small"
)
```

**Open-source (free, self-hosted)**:
```python
from sentence_transformers import SentenceTransformer
model = SentenceTransformer("BAAI/bge-base-en-v1.5")
embeddings = model.encode([chunk.page_content for chunk in chunks])
```

Store the embeddings in your vector database along with the chunk text and metadata (source document, page number, date).

## Step 3: Set Up the Vector Database

Pinecone is the fastest to deploy. Create an index with the same dimensionality as your embedding model (e.g., 1536 for `text-embedding-3-small`).

```python
import pinecone
pinecone.init(api_key="your-key", environment="us-west1-gcp")
index = pinecone.Index("company-docs")
index.upsert(vectors=[
    (str(i), emb, {"text": chunk.page_content, "source": chunk.metadata["source"]})
    for i, (chunk, emb) in enumerate(zip(chunks, embeddings))
])
```

**Alternative**: pgvector if you already run PostgreSQL. Add a vector column and index.

## Step 4: Build the Retrieval Pipeline

When a user asks a question, convert it to an embedding using the same model, then query the vector database for the top-k most similar chunks (k=3 to 5).

```python
query_embedding = client.embeddings.create(
    input=[user_question],
    model="text-embedding-3-small"
).data[0].embedding

results = index.query(
    vector=query_embedding,
    top_k=5,
    include_metadata=True
)
```

Retrieve the text from the top results. This is your context.

## Step 5: Generate the Answer with an LLM

Feed the retrieved context and the user question into an LLM prompt. The prompt must instruct the model to answer **only from the provided context**.

```python
context = "\n\n".join([r.metadata["text"] for r in results.matches])

prompt = f"""You are a helpful assistant for {company_name}. Answer the question using ONLY the context below. If the context doesn't contain the answer, say "I don't have that information."

Context:
{context}

Question: {user_question}

Answer:"""

response = client.chat.completions.create(
    model="gpt-4o",
    messages=[{"role": "user", "content": prompt}]
)
```

**Critical**: Never let the LLM use its own training data. The prompt must enforce grounding. Without this, you get hallucinations.

## Step 6: Add Citations

Users need to trust the answer. Append the source document name and page number to each answer.

```python
sources = list(set([r.metadata["source"] for r in results.matches]))
answer = response.choices[0].message.content
full_response = f"{answer}\n\n**Sources:** {', '.join(sources)}"
```

## Step 7: Deploy and Monitor

Use FastAPI to wrap the pipeline as an API endpoint. Deploy on a cloud VM or serverless (AWS Lambda, Google Cloud Run). Add logging for every query and response.

**Monitor**:
- **Retrieval precision**: Are the top-3 chunks actually relevant? Manually audit 100 queries per week.
- **Answer accuracy**: Does the LLM stick to the context? Use a separate LLM as a judge (e.g., GPT-4o to evaluate GPT-4o responses).
- **Latency**: Keep total response time under 3 seconds. If slower, reduce chunk count or switch to a smaller LLM.

## Real-World Stats

- **Pinecone**: Users see 95%+ retrieval recall with cosine similarity on 1536-dim embeddings (Pinecone blog, 2024).
- **OpenAI text-embedding-3-small**: 62.3% on MTEB benchmark, 2x cheaper than `text-embedding-ada-002`.
- **LangChain**: Used by 70% of RAG implementations in production (LangChain survey, 2024).

## Common Pitfalls

1. **No chunk overlap**: You lose context at boundaries. Always overlap.
2. **Wrong embedding model**: Use a model trained for retrieval (not classification). `text-embedding-3-small` or `bge-base-en-v1.5` are safe bets.
3. **Too many chunks**: k=10+ dilutes relevance. Stick to 3–5.
4. **No metadata filtering**: If your documents have dates or departments, filter the vector search by metadata. A 2023 document is irrelevant for a 2025 question.
5. **Ignoring user feedback**: Add a thumbs-up/down button. Log negative feedback and retrain your embedding model or adjust chunking strategy.

## Next Steps

- Add hybrid search (keyword + vector) for better recall on proper nouns and acronyms.
- Implement re-ranking with Cohere or Cross-Encoder to boost top-3 relevance.
- Connect to live data sources (APIs, databases) for real-time answers.

Building a RAG chatbot is not a one-week project. It’s an iterative process of tuning chunk size, embedding model, retrieval count, and prompt engineering. Start with 100 documents, test with real user queries, and scale from there. Your company’s knowledge base is only useful if people can actually find what they need. RAG makes that possible.