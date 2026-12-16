@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package com.wechatbot.app

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import org.json.JSONArray
import org.json.JSONObject

private data class BotSettings(
    val owners: List<Owner>, val privateTo: List<String>, val groupsTo: List<String>,
    val limits: JSONObject, val ownerChat: String,
) {
    companion object {
        fun from(o: JSONObject): BotSettings {
            val rt = o.optJSONObject("replyTo") ?: JSONObject()
            return BotSettings(
                o.optJSONArray("owners").mapObjects(Owner::from), rt.optJSONArray("private").strings(),
                rt.optJSONArray("groups").strings(), o.optJSONObject("limits") ?: JSONObject(), o.optString("ownerChat"),
            )
        }
    }
}

@Composable
fun SettingsScreen() {
    val app = LocalApp.current
    var s by remember { mutableStateOf<BotSettings?>(null) }
    var status by remember { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var binding by remember { mutableStateOf<JSONObject?>(null) }
    var manualOwner by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf<Owner?>(null) }
    var editConnection by remember { mutableStateOf(false) }

    LaunchedEffect(reload) {
        try {
            s = BotSettings.from(app.api.get("settings"))
            status = app.api.get("status")
            error = null
        } catch (e: Exception) {
            error = e.message
        }
        refreshing = false
    }

    fun put(body: JSONObject, msg: String = "已保存") = app.run {
        s = BotSettings.from(app.api.put("settings", body))
        app.say(msg)
    }
    fun putReply(private: List<String>, groups: List<String>) =
        put(JSONObject().put("replyTo", JSONObject().put("private", JSONArray(private)).put("groups", JSONArray(groups))))
    fun putLimit(key: String, value: Any) = put(JSONObject().put("limits", JSONObject().put(key, value)))

    Scaffold(
        topBar = { AppTopBar("设置") },
        contentWindowInsets = WindowInsets(0),
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        PullToRefreshBox(refreshing, { refreshing = true; reload++ }, Modifier.padding(padding).fillMaxSize()) {
            LazyColumn(Modifier.fillMaxSize()) {
                // ---- connection
                item {
                    SectionHeader("连接")
                    Panel(padding = 4.dp) {
                        val host = app.prefs.server.removePrefix("https://")
                        ListRow(
                            title = when {
                                error != null -> "连不上"
                                s != null -> "已连接"
                                else -> "正在连接…"
                            },
                            subtitle = if (error != null) "$error\n手机上的 Tailscale 开着吗？电脑上的机器人在运行吗？" else host,
                            leading = {
                                Box(Modifier.size(12.dp).clip(CircleShape).background(
                                    when { error != null -> MaterialTheme.colorScheme.error; s != null -> Mint; else -> Peach }))
                            },
                            trailing = { TextButton(onClick = { reload++ }) { Text("重新连接") } },
                        )
                        TextButton(onClick = { editConnection = !editConnection }, modifier = Modifier.padding(start = 6.dp)) {
                            Text(if (editConnection) "收起" else "手动修改连接", fontSize = 13.sp)
                        }
                        if (editConnection) ConnectionEditor { reload++ }
                    }
                }
                val st = s
                if (st != null) {
                    // ---- owners
                    item {
                        SectionHeader("主人（${st.owners.size}）")
                        Panel {
                            if (st.owners.isEmpty()) Muted("还没有主人。点下面的按钮，用你的微信给${botName()}发验证码就行。",
                                Modifier.padding(16.dp))
                            st.owners.forEachIndexed { i, o ->
                                if (i > 0) HorizontalDivider(Modifier.padding(start = 70.dp), color = Line)
                                val several = st.owners.size > 1
                                ListRow(
                                    title = o.name.ifBlank { o.wxid },
                                    subtitle = "微信号 ${o.wxid}" + if (o.admin && o.chat.isBlank())
                                        "（还没私聊过${botName()}，通知先发到「${st.ownerChat}」）" else "",
                                    leading = { LetterAvatar(o.name.ifBlank { o.wxid }, 42.dp, highlight = true) },
                                    titleExtra = if (o.admin && several) {
                                        { Tag("管理员", MintSoft, Color(0xFF237A6B)) }
                                    } else null,
                                    trailing = {
                                        Row(verticalAlignment = Alignment.CenterVertically) {
                                            if (several && !o.admin) TextButton(onClick = {
                                                app.run {
                                                    app.api.post("owners/admin", JSONObject().put("wxid", o.wxid))
                                                    app.say("以后系统通知发给${o.name.ifBlank { o.wxid }}")
                                                    reload++
                                                }
                                            }) { Text("设为管理员") }
                                            IconButton(onClick = { removing = o }) {
                                                Icon(Icons.Filled.Delete, contentDescription = "移除", tint = InkSoft)
                                            }
                                        }
                                    },
                                )
                            }
                            Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                                FilledTonalButton(onClick = {
                                    app.run { binding = app.api.post("owners/bind") }
                                }) {
                                    Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                                    Spacer(Modifier.width(4.dp))
                                    Text("添加主人")
                                }
                                Spacer(Modifier.width(8.dp))
                                TextButton(onClick = { manualOwner = true }) { Text("手动填微信号") }
                            }
                        }
                        Muted("主人按微信号认，别人改昵称、备注都冒充不了。主人什么都能用，不受下面的限制。" +
                            if (st.owners.size > 1) "系统通知（比如提醒没发出去）只发给管理员。" else "",
                            Modifier.padding(horizontal = 22.dp, vertical = 4.dp))
                    }

                    // ---- who the bot answers
                    item {
                        SectionHeader("${botName()}回复谁")
                        Panel(padding = 4.dp) {
                            ReplyScope(
                                title = "好友私聊", allLabel = "所有好友都回复", names = st.privateTo,
                                onAll = { all -> putReply(if (all) listOf("*") else emptyList(), st.groupsTo) },
                                onRemove = { n -> putReply(st.privateTo - n, st.groupsTo) },
                                onAdd = {
                                    app.pickContact("添加要回复的好友", PickKind.Friends) { c ->
                                        putReply((st.privateTo - "*" + c.name).distinct(), st.groupsTo)
                                    }
                                },
                            )
                            HorizontalDivider(color = Line)
                            ReplyScope(
                                title = "群聊（被 @ 时）", allLabel = "所有群都回复", names = st.groupsTo,
                                onAll = { all -> putReply(st.privateTo, if (all) listOf("*") else emptyList()) },
                                onRemove = { n -> putReply(st.privateTo, st.groupsTo - n) },
                                onAdd = {
                                    app.pickContact("添加要回复的群", PickKind.Groups) { c ->
                                        putReply(st.privateTo, (st.groupsTo - "*" + c.name).distinct())
                                    }
                                },
                            )
                        }
                        Muted("主人的私聊、群里主人 @ 它，还有「${st.ownerChat}」，都总是会回复。",
                            Modifier.padding(horizontal = 22.dp, vertical = 4.dp))
                    }

                    // ---- limits for everyone else
                    item {
                        SectionHeader("其他人能用什么")
                        Panel(padding = 4.dp) {
                            val daily = st.limits.optInt("dailyReplies", 10)
                            ListRow(
                                title = "每人每天最多回复", subtitle = "用完后当天提示一次，第二天恢复",
                                trailing = {
                                    Row(verticalAlignment = Alignment.CenterVertically) {
                                        IconButton(enabled = daily > 0, onClick = { putLimit("dailyReplies", (daily - 10).coerceAtLeast(0)) }) {
                                            Text("−", fontSize = 22.sp, color = Rose)
                                        }
                                        Text(if (daily == 0) "不限" else "$daily 次", fontWeight = FontWeight.SemiBold,
                                            modifier = Modifier.widthIn(min = 52.dp), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                                        IconButton(onClick = { putLimit("dailyReplies", daily + 10) }) {
                                            Text("+", fontSize = 22.sp, color = Rose)
                                        }
                                    }
                                },
                            )
                            listOf(
                                Triple("web", "联网查资料", "搜索、看网页"),
                                Triple("voice", "发语音", "会用掉每天的语音额度"),
                                Triple("reminders", "设提醒", "给自己设提醒"),
                                Triple("memos", "记备忘", "也包括记账和清单"),
                                Triple("tasks", "定时任务", "每次执行都要花一次 AI 费用"),
                            ).forEach { (k, t, sub) ->
                                HorizontalDivider(Modifier.padding(start = 16.dp), color = Line)
                                val on = st.limits.optBoolean(k)
                                ListRow(
                                    title = t, subtitle = sub,
                                    trailing = {
                                        Switch(on, { putLimit(k, it) },
                                            colors = SwitchDefaults.colors(checkedTrackColor = Rose))
                                    },
                                )
                            }
                        }
                    }

                    // ---- about
                    item {
                        SectionHeader("关于")
                        Panel(padding = 4.dp) {
                            val stat = status
                            ListRow(stringResource(R.string.app_name), "版本 ${BuildConfig.VERSION_NAME}",
                                leading = {
                                    androidx.compose.foundation.Image(
                                        androidx.compose.ui.res.painterResource(R.drawable.ic_launcher_avatar), null,
                                        Modifier.size(42.dp).clip(CircleShape),
                                    )
                                })
                            if (stat != null) {
                                val server = stat.optString("version")
                                if (server.isNotBlank() && server != BuildConfig.VERSION_NAME) {
                                    // The app and the bot are updated separately; say so when they differ.
                                    HorizontalDivider(Modifier.padding(start = 16.dp), color = Line)
                                    ListRow("机器人后台版本", server)
                                }
                                HorizontalDivider(Modifier.padding(start = 16.dp), color = Line)
                                ListRow("AI 模型", stat.optString("model"))
                                if (stat.optBoolean("voice")) {
                                    HorizontalDivider(Modifier.padding(start = 16.dp), color = Line)
                                    ListRow("今天的语音额度", "已用 ${stat.optInt("voiceCreditsToday")} / ${stat.optInt("voiceDailyCredits")} 字")
                                }
                            }
                        }
                        Spacer(Modifier.height(32.dp))
                    }
                }
            }
        }
    }

    // ---- dialogs
    binding?.let { b ->
        BindDialog(b, ownersBefore = s?.owners?.size ?: 0, onDone = { added ->
            binding = null
            if (added != null) {
                app.say("已添加主人：${added.name.ifBlank { added.wxid }}")
                reload++
            }
        })
    }
    if (manualOwner) {
        var wxid by remember { mutableStateOf("") }
        var name by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { manualOwner = false },
            title = { Text("手动添加主人") },
            text = {
                Column {
                    Muted("建议用「添加主人」发验证码：微信号是从资料卡读的，不会填错。")
                    OutlinedTextField(wxid, { wxid = it.trim() }, singleLine = true, label = { Text("微信号") },
                        modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
                    OutlinedTextField(name, { name = it }, singleLine = true, label = { Text("名字（可不填）") },
                        modifier = Modifier.fillMaxWidth().padding(top = 6.dp))
                }
            },
            confirmButton = {
                TextButton(enabled = wxid.isNotBlank(), onClick = {
                    manualOwner = false
                    app.run {
                        app.api.post("owners", JSONObject().put("wxid", wxid).put("name", name.trim()))
                        app.say("已添加")
                        reload++
                    }
                }) { Text("添加") }
            },
            dismissButton = { TextButton(onClick = { manualOwner = false }) { Text("取消") } },
        )
    }
    removing?.let { o ->
        ConfirmDialog("移除这个主人？", "${o.name}（微信号 ${o.wxid}）以后就和其他人一样，受限制。", "移除",
            onDismiss = { removing = null }) {
            app.run {
                app.api.delete("owners/${Api.enc(o.wxid)}")
                app.say("已移除")
                reload++
            }
        }
    }
}

@Composable
private fun ReplyScope(title: String, allLabel: String, names: List<String>, onAll: (Boolean) -> Unit,
                       onRemove: (String) -> Unit, onAdd: () -> Unit) {
    val all = "*" in names
    Column(Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                Muted(if (all) allLabel else if (names.isEmpty()) "只回复主人" else "只回复下面这些")
            }
            Switch(all, onAll, colors = SwitchDefaults.colors(checkedTrackColor = Rose))
        }
        if (!all) FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(top = 6.dp)) {
            names.forEach { n ->
                InputChip(
                    selected = false, onClick = { onRemove(n) }, label = { Text(n) },
                    avatar = { LetterAvatar(n, 22.dp) },
                    trailingIcon = { Icon(Icons.Filled.Close, contentDescription = "移除", modifier = Modifier.size(16.dp)) },
                )
            }
            AssistChip(onClick = onAdd, label = { Text("添加") },
                leadingIcon = { Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(16.dp)) })
        }
    }
}

/** Shows the one-time code and waits until someone binds with it. */
@Composable
private fun BindDialog(bind: JSONObject, ownersBefore: Int, onDone: (Owner?) -> Unit) {
    val app = LocalApp.current
    val code = bind.optString("code")
    val expires = (bind.optDouble("expires") * 1000).toLong()
    var left by remember { mutableLongStateOf((expires - System.currentTimeMillis()) / 1000) }
    var tick by remember { mutableIntStateOf(0) }
    var voided by remember { mutableStateOf(false) }   // too many wrong codes (or expired) on the bot's side
    LaunchedEffect(code) {
        while (left > 0) {
            delay(1000)
            left = (expires - System.currentTimeMillis()) / 1000
            if (++tick % 3 != 0) continue
            val raw = runCatching { app.api.get("settings") }.getOrNull() ?: continue
            val owners = runCatching { BotSettings.from(raw).owners }.getOrNull() ?: continue
            if (owners.size > ownersBefore) return@LaunchedEffect onDone(owners.last())
            if (raw.optJSONObject("binding")?.optBoolean("active", true) == false) {
                voided = true
                return@LaunchedEffect
            }
        }
    }
    // Closing without binding: void the code so nobody can use it later.
    val cancel = {
        app.run { app.api.delete("owners/bind") }
        onDone(null)
    }
    AlertDialog(
        onDismissRequest = cancel,
        title = { Text("添加主人") },
        text = {
            Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.fillMaxWidth()) {
                Text("用要当主人的那个微信，私聊「${botName()}」发送：", style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(12.dp))
                Box(Modifier.clip(MaterialTheme.shapes.medium).background(RoseSoft).padding(horizontal = 20.dp, vertical = 12.dp)) {
                    Text("绑定 $code", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = RoseDark,
                        fontFamily = FontFamily.Monospace, letterSpacing = 2.sp)
                }
                Spacer(Modifier.height(12.dp))
                Muted(when {
                    voided -> "这个验证码已经失效了（输错太多次或者过期了），关掉重新生成一个吧"
                    left > 0 -> "还剩 ${left / 60}:${"%02d".format(left % 60)}，绑定成功后这里会自动关闭"
                    else -> "验证码过期了，关掉重新生成一个吧"
                })
            }
        },
        confirmButton = { TextButton(onClick = cancel) { Text(if (left > 0 && !voided) "取消" else "关闭") } },
    )
}

@Composable
private fun ConnectionEditor(onSaved: () -> Unit) {
    Column(Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) {
        Muted(if (Prefs.DEFAULT_SERVER.isNotBlank()) "一般不用改：地址和口令在编译 APP 时已经写好。" else CONNECT_HINT,
            Modifier.padding(bottom = 6.dp))
        ConnectionForm(firstRun = false, onSaved = onSaved)
        Spacer(Modifier.height(8.dp))
    }
}
