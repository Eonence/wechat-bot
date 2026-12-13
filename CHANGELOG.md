# Changelog

English · [中文](CHANGELOG.zh-CN.md)

The version lives in `brain/VERSION`; the bot, the web app and the Android app share it. You can see it under
设置 → 关于 (Settings → About) in the app, or just ask the bot in WeChat which version it is.

## 1.0.0 (2026-12-13)

First release.

- Runs the official Linux WeChat in Docker and answers with the language model you set up (openai or anthropic format)
- Chat and questions, web lookups that end with the source link
- Reads pictures, PDFs, Word and Excel files
- Reminders: one-off, daily, weekdays, weekly, monthly, yearly, lunar; scheduled tasks, optionally with a condition
- Memos (which can become reminders), expenses, lists shared in groups
- Group summaries, a calculator, dates and the lunar calendar
- Long-term memory per person
- Shopping and local questions, using the sites people in your country use
- Voice replies (two common speech API formats)
- Android app and iPhone web app for reminders, memos, chat history, contacts and permissions
- Owners recognized by WeChat ID; what others may use, and how often, is set on the phone
