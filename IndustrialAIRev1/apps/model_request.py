"""Shared Ollama request settings for the CLI and dashboard."""


async def chat(client, *, model, **kwargs):
    # GPT-OSS uses a string level at the top of the Ollama request.
    # Other model families may accept only a boolean or no thinking option.
    family = model.rsplit('/', 1)[-1].split(':', 1)[0].casefold()
    if family == 'gpt-oss':
        kwargs['think'] = 'high'
    return await client.chat(model=model, **kwargs)
