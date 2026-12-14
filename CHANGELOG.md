# Changelog

English · [中文](CHANGELOG.zh-CN.md)

The version lives in `brain/VERSION`; the bot, the web app and the Android app share it. You can see it under
设置 → 关于 (Settings → About) in the app, or just ask the bot in WeChat which version it is.

## 1.0.1 (2026-12-14)

Fixes. This update changes both `bot/` and `brain/`: replace both folders and restart both containers
(WeChat then asks for a login confirmation on the phone). The Android app has a new version too (the add-owner dialog).

- With "reply to all friends / all groups" set on the phone, the bot now really reads every chat. Before, it kept
  watching only the chats listed in `WX_WATCH_CHATS`, so messages from anyone else were never seen.
- Messages that arrive while the bot is writing a reply get their own answer instead of being skipped.
- In a group, when two people @ the bot at the same time, both get an answer.
- Owner binding: "绑定：123456", "绑定 123 456", full-width digits or just the six digits all work; a wrong code says
  how many tries are left; a code of the wrong length gets a hint and doesn't count as a try; the bot no longer
  claims it has no binding feature; once a code is voided, the app's dialog says so.
- When a reminder or a scheduled task's result can't be sent (the person deleted the bot, or the chat was renamed),
  the owners get a message about it.
- When you change a friend's remark, their chat history, reminders, memos and reply settings follow the new name,
  and the bot doesn't answer old messages a second time.
- Senders are recognized per chat: two people with the same avatar are no longer taken for the same person (someone
  copying the owner's avatar could pass for the owner in a private chat).
- Conditional scheduled tasks send just the result, without "the condition is met, so…".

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
