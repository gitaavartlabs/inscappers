# Random DDGS URL Finder

Small Python script that asks a local Ollama model for about 100 words, picks 3 random words from that excerpt, searches DDGS, and prints clean website URLs from the first page of results.

## Requirements

- Python 3.8+
- Ollama running locally
- A pulled Ollama model, for example `llama3.2:3b`
- Python package: `ddgs`

Install the Python dependency:

```bash
pip install ddgs
```

Start Ollama if it is not already running:

```bash
ollama serve
```

Pull a model if needed:

```bash
ollama pull llama3.2:3b
```

## Usage

```bash
./random_ddgs_urls.py --model llama3.2
```

If you pass a base model name like `llama3.2`, the script checks installed Ollama tags and will use `llama3.2:3b` automatically when it is the only matching local model.

The random DDGS search words are displayed in the terminal before the URLs:

```text
DDGS search words: climate river storage
```

Example output:

```text
https://example.com/
https://another-site.org/
https://news-site.net/
```

## Useful Options

Show the generated excerpt and random query:

```bash
./random_ddgs_urls.py --model llama3.2 --show-excerpt --show-query
```

Hide the DDGS search words and print only URLs:

```bash
./random_ddgs_urls.py --model llama3.2 --quiet-query
```

Use a different Ollama model:

```bash
./random_ddgs_urls.py --model mistral
```

Use a different Ollama host:

```bash
./random_ddgs_urls.py --host http://localhost:11434 --model llama3.2
```

Change the number of DDGS results requested:

```bash
./random_ddgs_urls.py --model llama3.2 --max-results 20
```

## What It Prints

The script prints only clean website root URLs, one per line. Query strings, paths, fragments, and duplicate hosts are removed.

For example, a result like:

```text
https://www.example.com/some/page?x=1
```

is printed as:

```text
https://example.com/
```
