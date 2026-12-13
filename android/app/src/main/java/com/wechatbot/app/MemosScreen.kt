@file:OptIn(ExperimentalMaterial3Api::class)

package com.wechatbot.app

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Create
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

@Composable
fun MemosScreen() {
    val app = LocalApp.current
    var memos by remember { mutableStateOf<List<Memo>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }
    var adding by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf<Memo?>(null) }

    LaunchedEffect(reload) {
        try {
            memos = app.api.get("memos").optJSONArray("memos").mapObjects(Memo::from)
            error = null
        } catch (e: Exception) {
            error = e.message
        }
        refreshing = false
    }

    Scaffold(
        topBar = { AppTopBar("备忘", "大家让${botName()}记下的事") },
        floatingActionButton = {
            ExtendedFloatingActionButton(
                onClick = { adding = true }, icon = { Icon(Icons.Filled.Add, contentDescription = null) },
                text = { Text("记一条") }, containerColor = Rose, contentColor = Color.White,
            )
        },
        contentWindowInsets = WindowInsets(0),
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        PullToRefreshBox(refreshing, { refreshing = true; reload++ }, Modifier.padding(padding).fillMaxSize()) {
            LazyColumn(Modifier.fillMaxSize()) {
                item { SearchField(query, { query = it }, "搜索备忘") }
                when {
                    error != null && memos == null -> item { ErrorBox(error!!) { reload++ } }
                    memos == null -> item { LoadingBox() }
                    else -> {
                        val q = query.trim()
                        val shown = memos!!.filter { q.isEmpty() || it.content.contains(q, true) || it.person.contains(q, true) }
                        if (shown.isEmpty()) item {
                            EmptyState(Icons.Filled.Create, if (q.isEmpty()) "还没有备忘" else "没找到",
                                "在微信里跟${botName()}说「帮我记一下……」，或者点右下角自己记。")
                        }
                        shown.groupBy { it.person }.forEach { (person, list) ->
                            item(key = "h$person") {
                                SectionHeader(person.ifBlank { "未知" })
                            }
                            item(key = "l$person") {
                                Panel {
                                    list.forEachIndexed { i, m ->
                                        if (i > 0) HorizontalDivider(Modifier.padding(start = 16.dp), color = Line)
                                        Row(Modifier.fillMaxWidth().padding(start = 16.dp, top = 10.dp, bottom = 10.dp, end = 4.dp),
                                            verticalAlignment = Alignment.CenterVertically) {
                                            Column(Modifier.weight(1f)) {
                                                Text(m.content, style = MaterialTheme.typography.bodyLarge)
                                                Text(m.saved, fontSize = 12.sp, color = InkSoft)
                                            }
                                            IconButton(onClick = {
                                                app.open(Route.EditReminder(null,
                                                    ReminderPreset(m.content, m.chat, m.isGroup, m.person)))
                                            }) {
                                                Icon(Icons.Filled.Notifications, contentDescription = "设成提醒", tint = Rose,
                                                    modifier = Modifier.size(20.dp))
                                            }
                                            IconButton(onClick = { deleting = m }) {
                                                Icon(Icons.Filled.Delete, contentDescription = "删除", tint = InkSoft,
                                                    modifier = Modifier.size(20.dp))
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        item { Spacer(Modifier.height(96.dp)) }
                    }
                }
            }
        }
    }

    if (adding) {
        var text by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { adding = false },
            title = { Text("记一条备忘") },
            text = {
                OutlinedTextField(text, { text = it }, modifier = Modifier.fillMaxWidth().heightIn(min = 120.dp),
                    placeholder = { Text("比如：车停在 B2 层 37 号") }, shape = MaterialTheme.shapes.medium)
            },
            confirmButton = {
                TextButton(enabled = text.isNotBlank(), onClick = {
                    adding = false
                    app.run {
                        app.api.post("memos", JSONObject().put("content", text.trim()))
                        app.say("已记下")
                        reload++
                    }
                }) { Text("保存") }
            },
            dismissButton = { TextButton(onClick = { adding = false }) { Text("取消") } },
        )
    }
    deleting?.let { m ->
        ConfirmDialog("删除这条备忘？", m.content, "删除", onDismiss = { deleting = null }) {
            app.run {
                app.api.delete("memos/${m.id}")
                app.say("已删除")
                reload++
            }
        }
    }
}
