@file:OptIn(ExperimentalMaterial3Api::class)

package com.wechatbot.app

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Build
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.Duration

@Composable
fun ChatsScreen() {
    val app = LocalApp.current
    var chats by remember { mutableStateOf<List<ChatSummary>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }

    LaunchedEffect(reload) {
        try {
            chats = app.api.get("chats").optJSONArray("chats").mapObjects(ChatSummary::from)
            error = null
        } catch (e: Exception) {
            error = e.message
        }
        refreshing = false
    }

    Scaffold(
        topBar = { AppTopBar("对话", "${botName()}在微信里的聊天记录") },
        contentWindowInsets = WindowInsets(0),
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        PullToRefreshBox(refreshing, { refreshing = true; reload++ }, Modifier.padding(padding).fillMaxSize()) {
            LazyColumn(Modifier.fillMaxSize()) {
                item { SearchField(query, { query = it }, "搜索会话") }
                when {
                    error != null && chats == null -> item { ErrorBox(error!!) { reload++ } }
                    chats == null -> item { LoadingBox() }
                    chats!!.isEmpty() -> item { EmptyState(Icons.AutoMirrored.Filled.List, "还没有聊天记录") }
                    else -> item {
                        Panel {
                            chats!!.filter { query.isBlank() || it.title.contains(query.trim(), true) }.forEachIndexed { i, c ->
                                if (i > 0) HorizontalDivider(Modifier.padding(start = 72.dp), color = Line)
                                val who = when {
                                    c.lastRole == "assistant" -> "${botName()}："
                                    c.isGroup && c.lastSender.isNotBlank() -> "${c.lastSender}："
                                    else -> ""
                                }
                                ListRow(
                                    title = c.title, subtitle = who + c.lastText.replace('\n', ' '),
                                    onClick = { app.open(Route.ChatLog(c.key, c.title, c.isGroup)) },
                                    leading = { LetterAvatar(c.title, 44.dp, group = c.isGroup) },
                                    trailing = { Text(shortStamp(c.lastTime), fontSize = 12.sp, color = InkSoft) },
                                )
                            }
                        }
                    }
                }
                item { Spacer(Modifier.height(24.dp)) }
            }
        }
    }
}

@Composable
fun ChatLogScreen(key: String, title: String, isGroup: Boolean) {
    val app = LocalApp.current
    var messages by remember { mutableStateOf<List<ChatMessage>>(emptyList()) }
    var start by remember { mutableIntStateOf(0) }
    var total by remember { mutableIntStateOf(0) }
    var loaded by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var loadingMore by remember { mutableStateOf(false) }
    val list = rememberLazyListState()

    LaunchedEffect(key) {
        try {
            val r = app.api.get("chats/${Api.enc(key)}/messages?limit=60")
            messages = r.optJSONArray("messages").mapObjects(ChatMessage::from)
            start = r.optInt("start"); total = r.optInt("total")
            loaded = true
            if (messages.isNotEmpty()) list.scrollToItem(messages.size)
        } catch (e: Exception) {
            error = e.message
        }
    }

    Scaffold(
        topBar = { AppTopBar(title, if (isGroup) "群聊 · $total 条" else "私聊 · $total 条", back = true) },
        containerColor = Color(0xFFF7F0F1),
    ) { padding ->
        when {
            error != null -> Box(Modifier.padding(padding)) { ErrorBox(error!!) { app.back(); app.open(Route.ChatLog(key, title, isGroup)) } }
            !loaded -> Box(Modifier.padding(padding)) { LoadingBox() }
            else -> LazyColumn(Modifier.padding(padding).fillMaxSize(), state = list,
                contentPadding = androidx.compose.foundation.layout.PaddingValues(vertical = 8.dp)) {
                if (start > 0) item {
                    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                        TextButton(enabled = !loadingMore, onClick = {
                            loadingMore = true
                            app.run {
                                try {
                                    val r = app.api.get("chats/${Api.enc(key)}/messages?limit=60&before=$start")
                                    val older = r.optJSONArray("messages").mapObjects(ChatMessage::from)
                                    messages = older + messages
                                    start = r.optInt("start")
                                    list.scrollToItem(older.size)
                                } finally {
                                    loadingMore = false
                                }
                            }
                        }) { Text(if (loadingMore) "加载中…" else "查看更早的消息") }
                    }
                }
                items(messages.size) { i ->
                    val m = messages[i]
                    val prev = messages.getOrNull(i - 1)
                    val gap = prev == null || run {
                        val a = parseApiTime(prev.time); val b = parseApiTime(m.time)
                        a == null || b == null || Duration.between(a, b).toMinutes() >= 10
                    }
                    if (gap) Text(
                        parseApiTime(m.time)?.let { "${dayLabel(it.toLocalDate(), false)} ${hhmm(it.toLocalTime())}" } ?: m.time,
                        fontSize = 12.sp, color = InkSoft, modifier = Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 4.dp),
                        textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                    )
                    Bubble(m, isGroup)
                }
            }
        }
    }
}

@Composable
private fun Bubble(m: ChatMessage, isGroup: Boolean) {
    val mine = m.role == "assistant"
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp),
        horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start,
        verticalAlignment = Alignment.Top,
    ) {
        if (!mine) {
            LetterAvatar(m.sender.ifBlank { "?" }, 36.dp, highlight = m.owner)
            Spacer(Modifier.width(8.dp))
        }
        Column(Modifier.weight(1f, fill = false), horizontalAlignment = if (mine) Alignment.End else Alignment.Start) {
            if (!mine && isGroup) Text(
                m.sender + if (m.relation.isNotBlank()) "（${m.relation}）" else if (m.owner) "（主人）" else "",
                fontSize = 12.sp, color = InkSoft, modifier = Modifier.padding(start = 4.dp, bottom = 2.dp),
            )
            Surface(
                color = if (mine) Rose else Color.White,
                shape = RoundedCornerShape(
                    topStart = if (mine) 16.dp else 4.dp, topEnd = if (mine) 4.dp else 16.dp,
                    bottomStart = 16.dp, bottomEnd = 16.dp,
                ),
            ) {
                Text(
                    m.text.ifBlank { "[${m.type}]" }, color = if (mine) Color.White else Ink,
                    style = MaterialTheme.typography.bodyLarge, modifier = Modifier.widthIn(max = 280.dp).padding(horizontal = 12.dp, vertical = 8.dp),
                )
            }
            m.actions.forEach { a ->
                Row(Modifier.padding(top = 3.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Filled.Build, contentDescription = null, tint = InkSoft, modifier = Modifier.size(12.dp))
                    Spacer(Modifier.width(4.dp))
                    Text(a, fontSize = 12.sp, color = InkSoft, maxLines = 2, overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.widthIn(max = 260.dp))
                }
            }
        }
        if (mine) {
            Spacer(Modifier.width(8.dp))
            Image(
                painter = painterResource(R.drawable.ic_launcher_avatar), contentDescription = botName(),
                modifier = Modifier.size(36.dp).clip(CircleShape),
            )
        }
    }
}
