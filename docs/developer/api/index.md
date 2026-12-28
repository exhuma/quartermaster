# Python API reference

Sphinx creates this page from the docstrings of the server.
It contains the main modules that Python can import without a configured server.
`app.main` is not here, because its import starts the application.
The [contract](../contract.md) describes its endpoints.

## Configuration

```{eval-rst}
.. automodule:: app.config
```

## Kit discovery and selection

```{eval-rst}
.. automodule:: app.kits
```

```{eval-rst}
.. automodule:: app.domains
```

```{eval-rst}
.. automodule:: app.domain_ids
```

## Roles, teams and visibility

```{eval-rst}
.. automodule:: app.sign_in
```

```{eval-rst}
.. automodule:: app.authz
```

```{eval-rst}
.. automodule:: app.visibility
```

```{eval-rst}
.. automodule:: app.catalog_rules
```

```{eval-rst}
.. automodule:: app.mandatory
```

## Resolver pipeline

```{eval-rst}
.. automodule:: app.resolver
```

```{eval-rst}
.. automodule:: app.clarification
```

```{eval-rst}
.. automodule:: app.context_filter
```

```{eval-rst}
.. automodule:: app.domain_matching
```

## Kits as skills

```{eval-rst}
.. automodule:: app.skills.generate
```

```{eval-rst}
.. automodule:: app.skills.catalog
```

## Selection and ranking

```{eval-rst}
.. automodule:: app.retrieval
```

```{eval-rst}
.. automodule:: app.retrieval_documents
```

```{eval-rst}
.. automodule:: app.retrieval_index
```

```{eval-rst}
.. automodule:: app.rerank
```

```{eval-rst}
.. automodule:: app.sections
```

```{eval-rst}
.. automodule:: app.embeddings
```

```{eval-rst}
.. automodule:: app.llm
```

## Serving

```{eval-rst}
.. automodule:: app.webui
```

```{eval-rst}
.. automodule:: app.docs_site
```

## Version

```{eval-rst}
.. automodule:: app.version
```
