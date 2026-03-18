# Kansas City Chiefs News Bot

Telegram bot que monitoriza notícias dos Kansas City Chiefs e envia apenas artigos novos (sem repetições).

Verifica as fontes a cada hora e envia só o que ainda não foi enviado.

## Fontes

| Fonte | Método |
|-------|--------|
| [Arrowhead Addict](https://arrowheadaddict.com) | RSS feed |
| [Arrowhead Pride](https://www.arrowheadpride.com) | RSS feed |
| [NFL.com](https://www.nfl.com) | SerpAPI Google News |

## Configuração

Cria o ficheiro `chiefs_bot.env` (não commitado):

```env
CHIEFS_BOT_TOKEN=TOKEN_DO_BOT
CHIEFS_CHAT_ID=CHAT_ID_DE_DESTINO
SERPAPI_KEY=CHAVE_SERPAPI
```

## Instalação (systemd)

```bash
sudo cp chiefs-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable chiefs-bot
sudo systemctl start chiefs-bot
```

Conteúdo do `chiefs-bot.service`:

```ini
[Unit]
Description=Kansas City Chiefs News Bot
After=network.target

[Service]
Type=simple
User=garminbot
WorkingDirectory=/path/to/scripts
EnvironmentFile=/path/to/scripts/chiefs_bot.env
ExecStart=/usr/bin/python3 /path/to/scripts/chiefs_bot.py
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
```

## Estado

As URLs já enviadas são guardadas em `chiefs_seen.json` (excluído do git). Máximo de 500 URLs guardados — as mais antigas são descartadas automaticamente.

## Notas

- Verifica de hora a hora
- Arrowhead Pride não tem RSS público acessível — se o RSS falhar, os artigos não aparecem (sem Playwright para este bot, por legeireza)
- NFL.com requer SerpAPI — sem a key, essa fonte é ignorada
