# TokenFarm

Обработка наград Fortnite и личные уведомления Telegram. Основа — [pirate-token-farm](https://github.com/kiingofhate/pirate-token-farm), лицензия MIT.

Релизы содержат TokenFarm_vVERSION.exe и TokenFarm_vVERSION.zip.
Программа проверяет обновления при запуске. Обновляет только уже установленные компоненты, сохраняет настройки, проверяет SHA-256 файлов. При ошибке установки восстанавливает предыдущие файлы.

Сервер работает на Vercel. BOT_TOKEN, CHAT_ID и CLIENT_KEY задаются только в настройках окружения Vercel.
Секрет CLIENT_KEY и переменная RELAY_URL также задаются в GitHub Actions. Токен Telegram и ID получателя в приложение не включаются.
Локальные .env и build_config.py исключены из Git. Функция уведомления разрешает только два фиксированных события и одного настроенного получателя.

Onefile-сборка PyInstaller использует процесс распаковки и процесс приложения.
