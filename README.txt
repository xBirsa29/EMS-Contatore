EMS Discord Bot

File:
- bot.py
- requirements.txt

Configurazione hosting:
- Language: Python
- Branch: main (se il repository usa main)
- Build command: pip install -r requirements.txt
- Start command: python bot.py
- Environment variable: DISCORD_TOKEN = token del bot Discord

Dopo il deploy:
1. Invita il bot con gli scope bot e applications.commands.
2. Concedi al bot i permessi View Channels, Send Messages, Embed Links e Read Message History.
3. Nel canale desiderato esegui /setup_ems (serve il permesso Gestisci server).
4. Il bot pubblica un solo pannello con i pulsanti +1 Kit e +1 Cura.
5. Ogni pulsante attribuisce la registrazione all'account Discord che lo ha premuto.
6. /annulla_ems annulla l'ultima registrazione (serve Gestisci server).

I conteggi sono settimanali (settimana ISO, fuso Europe/Berlin). I dati delle settimane precedenti restano nel database SQLite.
IMPORTANTE: l'hosting deve conservare il file ems.sqlite3 tra i riavvii/deploy. Se offre un disco persistente, montarlo nella cartella del progetto e impostare DB_PATH su quel percorso.
Non condividere mai DISCORD_TOKEN.
