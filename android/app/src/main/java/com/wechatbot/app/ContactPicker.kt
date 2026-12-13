@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package com.wechatbot.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONObject

enum class PickKind { Any, Friends, Groups }

/** Asked for by a screen; shown full-screen on top of everything by BotApp. */
class PickRequest(val title: String, val kind: PickKind, val onPick: (Contact) -> Unit)

/** Full-screen chooser over everyone the bot can reach: 通讯录 + chat history, searchable. */
@Composable
fun ContactPicker(title: String, kind: PickKind = PickKind.Any, onDismiss: () -> Unit, onPick: (Contact) -> Unit) {
    val app = LocalApp.current
    var all by remember { mutableStateOf<List<Contact>?>(null) }
    var syncedAt by remember { mutableStateOf("") }
    var syncing by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var query by remember { mutableStateOf("") }
    var filter by remember { mutableStateOf(kind) }
    var manual by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }

    fun apply(o: JSONObject) {
        all = o.optJSONArray("contacts").mapObjects(Contact::from)
        syncedAt = o.optString("syncedAt")
        error = null
    }

    LaunchedEffect(reload) {
        try {
            apply(app.api.get("contacts"))
        } catch (e: Exception) {
            error = e.message
        }
    }
    val sync = {
        syncing = true
        app.run {
            try {
                apply(app.api.post("contacts/sync"))
                app.say("通讯录已更新，共 ${all?.size ?: 0} 个")
            } finally {
                syncing = false
            }
        }
    }

    FullScreenBox {
        Scaffold(
            topBar = {
                TopAppBar(
                    title = {
                        Column {
                            Text(title)
                            Muted(if (syncedAt.isBlank()) "通讯录还没同步过" else "通讯录同步于 ${shortStamp(syncedAt)}",
                                maxLines = 1)
                        }
                    },
                    navigationIcon = {
                        IconButton(onClick = onDismiss) { Icon(Icons.Filled.Close, contentDescription = "关闭") }
                    },
                    actions = {
                        if (syncing) CircularProgressIndicator(Modifier.size(22.dp).padding(end = 4.dp), strokeWidth = 2.dp)
                        else IconButton(onClick = sync) { Icon(Icons.Filled.Refresh, contentDescription = "同步通讯录") }
                        Spacer(Modifier.width(8.dp))
                    },
                    colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
                )
            },
            containerColor = MaterialTheme.colorScheme.background,
        ) { padding ->
            Column(Modifier.padding(padding).fillMaxSize()) {
                SearchField(query, { query = it }, "搜索名字或身份")
                if (kind == PickKind.Any) {
                    Row(Modifier.padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf(PickKind.Any to "全部", PickKind.Friends to "好友", PickKind.Groups to "群聊").forEach { (k, l) ->
                            FilterChip(
                                selected = filter == k, onClick = { filter = k }, label = { Text(l) },
                                colors = FilterChipDefaults.filterChipColors(selectedContainerColor = RoseSoft),
                            )
                        }
                    }
                }
                when {
                    error != null && all == null -> ErrorBox(error!!) { reload++ }
                    all == null -> LoadingBox()
                    else -> {
                        val q = query.trim()
                        val shown = all!!.filter { c ->
                            (filter == PickKind.Any || (filter == PickKind.Groups) == c.isGroup) &&
                                (q.isEmpty() || c.name.contains(q, true) || c.relation.contains(q, true))
                        }
                        val recent = shown.filter { it.recent.isNotBlank() || it.self }
                        val others = shown.filter { it.recent.isBlank() && !it.self }.sortedWith { a, b -> ZH.compare(a.name, b.name) }
                        LazyColumn(Modifier.fillMaxSize()) {
                            if (shown.isEmpty()) item {
                                EmptyState(Icons.Filled.Person, "没找到",
                                    if (syncedAt.isBlank()) "点右上角同步一下微信通讯录" else "可以换个关键词，或者手动输入")
                            }
                            if (recent.isNotEmpty()) {
                                item { SectionHeader("最近聊过") }
                                item { Panel { recent.forEachIndexed { i, c -> ContactRow(c, i > 0) { onPick(c) } } } }
                            }
                            if (others.isNotEmpty()) {
                                item { SectionHeader(if (filter == PickKind.Groups) "群聊" else "通讯录") }
                                item { Panel { others.forEachIndexed { i, c -> ContactRow(c, i > 0) { onPick(c) } } } }
                            }
                            item {
                                TextButton(onClick = { manual = true }, modifier = Modifier.padding(12.dp)) {
                                    Icon(Icons.Filled.Edit, contentDescription = null, modifier = Modifier.size(18.dp))
                                    Spacer(Modifier.width(6.dp))
                                    Text("找不到？手动输入名字")
                                }
                            }
                            item {
                                Muted("没保存到通讯录的群不会出现在通讯录里；群里有人发过消息之后就会出现在这里。",
                                    Modifier.padding(horizontal = 24.dp))
                                Spacer(Modifier.height(32.dp))
                            }
                        }
                    }
                }
            }
        }
    }

    if (manual) {
        var name by remember { mutableStateOf(query) }
        var group by remember { mutableStateOf(kind == PickKind.Groups) }
        AlertDialog(
            onDismissRequest = { manual = false },
            title = { Text("手动输入") },
            text = {
                Column {
                    OutlinedTextField(name, { name = it }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                        label = { Text("和微信里显示的一样（备注名或群名）") })
                    if (kind == PickKind.Any) Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Switch(group, { group = it })
                        Spacer(Modifier.width(8.dp))
                        Text("这是一个群")
                    }
                }
            },
            confirmButton = {
                TextButton(enabled = name.isNotBlank(), onClick = {
                    manual = false
                    onPick(Contact(name.trim(), group, "", false, "", false))
                }) { Text("确定") }
            },
            dismissButton = { TextButton(onClick = { manual = false }) { Text("取消") } },
        )
    }
}

@Composable
private fun ContactRow(c: Contact, divider: Boolean, onClick: () -> Unit) {
    if (divider) HorizontalDivider(Modifier.padding(start = 70.dp), color = Line)
    ListRow(
        title = if (c.self) "${c.name}（自己的备忘）" else c.name,
        subtitle = when {
            c.isGroup -> "群聊" + (if (c.recent.isNotBlank()) " · ${shortStamp(c.recent)}" else "")
            c.recent.isNotBlank() -> "最近 ${shortStamp(c.recent)}"
            else -> null
        },
        onClick = onClick,
        leading = { LetterAvatar(c.name, 40.dp, group = c.isGroup, highlight = c.isOwner) },
        titleExtra = {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                if (c.isOwner) Tag("主人")
                if (c.relation.isNotBlank()) Tag(c.relation, PeachSoft, androidx.compose.ui.graphics.Color(0xFF8A4A22))
            }
        },
    )
}
