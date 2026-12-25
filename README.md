# Friday

A voice assistant for Windows that runs on your own PC. Hold **Ctrl + Space**, say what you want, and let go.

| Say | What happens |
| --- | --- |
| "Open VS Code" | Opens WhatsApp, VS Code, Brave, your files, YouTube, Gmail or your calendar |
| "Play lo-fi music on YouTube" | Plays the top result. "Search YouTube for..." shows the results, and web searches work too |
| "Play the first video" | Plays that video from the YouTube page that is open, or opens YouTube first |
| "Open VS Code and write a doubly linked list" | Writes the code into a new file in `Documents\Friday code` and opens it in VS Code. C++ unless you name a language. It never runs the code |
| "Tell Rahul I'll be ten minutes late" | Types it in WhatsApp and reads it back. It goes out when you say **"send"** |
| "Schedule a dentist appointment on Tuesday at 5" | Checks for clashes, asks you to confirm, and adds it when you say **"yes"** |
| "What do I have tomorrow?" | Reads your calendar |
| "Move the dentist to 6:30" or "Cancel the dentist" | Asks first, then changes your calendar |
| "Write an email to my professor asking for two more days" | Opens Gmail with it filled in. You press Send |
| "Reduce your volume", "don't speak, just text", "speak again", "talk slower", "change your voice" or "move to the top left" | Changes her own settings and remembers them |

You can change a draft before it goes ("make it 20 minutes"), or say "no" to drop it. You can also type to Friday, or hold the orb with the mouse instead of the keys.

## Set up

You need Windows 11 or 10, about 14 GB of free space, and an NVIDIA card with 8 GB of memory for quick answers.

1. On GitHub, choose **Code**, then **Download ZIP**. Extract it somewhere permanent, such as `Documents\friday`.
2. Double-click **setup.bat**. It installs Python and Ollama if they're missing, and downloads the models (about 7 GB in all). If it stops, run it again and it carries on.
3. Open **Friday** from your desktop. Windows may ask to allow the microphone.

To start Friday whenever you sign in, run `setup.bat -StartWithWindows` from a terminal.

### Contacts

Right-click Friday's tray icon and choose **Open contacts and settings**. Put your contacts file in the `contacts` folder. Any of these work:

- a Google Contacts export (CSV)
- a phone export (`.vcf`)
- your own `contacts.csv`, with the columns `name,phone,email,aliases`. Separate aliases with `;`, for example `mom;mummy`

Numbers without a country code get +91, which you can change in `settings.toml`.

### Google Calendar

This is a one-time sign-in, using a key that belongs to you.

1. Open the [Google Cloud console](https://console.cloud.google.com/), create a project called Friday, and enable the [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com).
2. Open [Google Auth Platform](https://console.cloud.google.com/auth/overview), choose **Get started**, and pick **External** as the audience.
3. Under **Audience**, choose **Publish app**. If you leave it in testing, Google signs you out every 7 days.
4. Under **Clients**, create a client of type **Desktop app** and download its JSON file.
5. Rename the file to `google-client.json` and put it in the folder that **Open contacts and settings** opens.
6. Right-click the tray icon and choose **Connect Google Calendar**. Google warns that the app isn't verified, because it's your own. Choose **Advanced**, then continue.

## Privacy

Speech, language and voice all run on your PC. Friday goes online only for what you ask: opening websites, finding videos on YouTube, WhatsApp, and Google Calendar. Contacts, settings and the Google sign-in are kept in `%APPDATA%\Friday`, outside this folder.

Friday can only do what is in the table. The language model picks from that fixed list and can't run anything else. "Send" and "yes" are checked by plain code, not by the model.

## Settings

`settings.toml` has the shortcut key, Friday's voice, the language model, the country code, and the corner the orb sits in. Restart Friday after a change.

After 3 quiet minutes Friday frees the memory her models use, so the first reply after a break takes about 2 seconds longer. `rest_after` changes that, and 0 turns it off.

## Remove it

Delete this folder, `%APPDATA%\Friday` and the desktop shortcut. Then uninstall Ollama from Windows settings, and delete `.ollama` in your user folder to get the model's 5 GB back.

## Work on it

```
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```

`friday/assistant.py` holds the conversation, `brain.py` the language model and its list of actions, `desktop.py` the apps and WhatsApp, `gcal.py` the calendar, `voice.py` speech, and `ui/` the orb. Speech uses [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) with Whisper and [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M).
