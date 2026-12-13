@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package com.wechatbot.app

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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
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
import androidx.compose.material3.Text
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import org.json.JSONObject

val RELATIONS = listOf("我", "爸爸", "妈妈", "爷爷", "奶奶", "外公", "外婆", "老公", "老婆", "儿子", "女儿",
    "哥哥", "姐姐", "弟弟", "妹妹", "朋友", "同事", "同学")

@Composable
fun PeopleScreen() {
    val app = LocalApp.current
    var people by remember { mutableStateOf<List<Person>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var refreshing by remember { mutableStateOf(false) }
    var syncing by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }

    LaunchedEffect(reload, app.peopleVersion) {
        try {
            people = app.api.get("people").optJSONArray("people").mapObjects(Person::from)
            error = null
        } catch (e: Exception) {
            error = e.message
        }
        refreshing = false
    }

    Scaffold(
        topBar = {
            AppTopBar("联系人", "给每个人标上身份，${botName()}记得更准") {
                if (syncing) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                else IconButton(onClick = {
                    syncing = true
                    app.run {
                        try {
                            app.api.post("contacts/sync")
                            app.say("已从微信通讯录同步")
                            reload++
                        } finally {
                            syncing = false
                        }
                    }
                }) { Icon(Icons.Filled.Refresh, contentDescription = "同步微信通讯录") }
                Spacer(Modifier.width(8.dp))
            }
        },
        contentWindowInsets = WindowInsets(0),
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        PullToRefreshBox(refreshing, { refreshing = true; reload++ }, Modifier.padding(padding).fillMaxSize()) {
            LazyColumn(Modifier.fillMaxSize()) {
                item { SearchField(query, { query = it }, "搜索名字、身份或备注") }
                when {
                    error != null && people == null -> item { ErrorBox(error!!) { reload++ } }
                    people == null -> item { LoadingBox() }
                    else -> {
                        val q = query.trim()
                        val shown = people!!.filter {
                            q.isEmpty() || it.name.contains(q, true) || it.relation.contains(q, true) ||
                                it.notes.contains(q, true) || it.wxid.contains(q, true)
                        }
                        if (shown.isEmpty()) item {
                            EmptyState(Icons.Filled.Person, "没有人", "点右上角从微信通讯录同步")
                        }
                        val groups = listOf(
                            "主人" to shown.filter { it.isOwner },
                            "聊过天的" to shown.filter { !it.isOwner && it.lastSeen.isNotBlank() },
                            "通讯录里的好友" to shown.filter { !it.isOwner && it.lastSeen.isBlank() }
                                .sortedWith { a, b -> ZH.compare(a.name, b.name) },
                        )
                        groups.filter { it.second.isNotEmpty() }.forEach { (title, list) ->
                            item(key = title) { SectionHeader("$title（${list.size}）") }
                            item(key = "$title-list") {
                                Panel {
                                    list.forEachIndexed { i, p ->
                                        if (i > 0) HorizontalDivider(Modifier.padding(start = 70.dp), color = Line)
                                        PersonRow(p) { app.open(Route.EditPerson(p)) }
                                    }
                                }
                            }
                        }
                        item { Spacer(Modifier.height(24.dp)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun PersonRow(p: Person, onClick: () -> Unit) {
    val bot = botName()
    val sub = buildList {
        if (p.wxid.isNotBlank()) add("微信号 ${p.wxid}")
        if (p.notes.isNotBlank()) add(p.notes)
        else if (p.facts.isNotEmpty()) add("记得 ${p.facts.size} 件事")
        if (p.lastSeen.isBlank()) add("还没和${bot}聊过")
    }.joinToString(" · ")
    ListRow(
        title = p.name, subtitle = sub, onClick = onClick,
        leading = { LetterAvatar(p.name, 42.dp, highlight = p.isOwner) },
        titleExtra = {
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                if (p.isOwner) Tag("主人")
                if (p.relation.isNotBlank()) Tag(p.relation, PeachSoft, Color(0xFF8A4A22))
            }
        },
        trailing = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = null, tint = InkSoft) },
    )
}

@Composable
fun PersonEditor(person: Person) {
    val app = LocalApp.current
    var relation by remember { mutableStateOf(person.relation) }
    var notes by remember { mutableStateOf(person.notes) }
    var saving by remember { mutableStateOf(false) }

    Scaffold(
        topBar = { AppTopBar(person.name, back = true) },
        bottomBar = {
            Box(Modifier.fillMaxWidth().navigationBarsPadding().imePadding().padding(horizontal = 16.dp, vertical = 10.dp)) {
                Button(
                    enabled = !saving, modifier = Modifier.fillMaxWidth().height(50.dp), shape = MaterialTheme.shapes.medium,
                    onClick = {
                        saving = true
                        app.run {
                            try {
                                app.api.put("people/${Api.enc(person.key)}",
                                    JSONObject().put("relation", relation.trim()).put("notes", notes.trim()))
                                app.say("已保存，${app.bot}以后会按这个身份称呼和记忆")
                                app.peopleVersion++
                                app.back()
                            } finally {
                                saving = false
                            }
                        }
                    },
                ) { Text("保存") }
            }
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize().verticalScroll(rememberScrollState())) {
            Column(Modifier.fillMaxWidth().padding(vertical = 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                LetterAvatar(person.name, 72.dp, highlight = person.isOwner)
                Spacer(Modifier.height(8.dp))
                Text(person.name, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                Muted(listOfNotNull(
                    person.wxid.takeIf { it.isNotBlank() }?.let { "微信号 $it" },
                    if (person.isOwner) "主人" else null,
                    person.lastSeen.takeIf { it.isNotBlank() }?.let { "最近 ${shortStamp(it)}" } ?: "还没聊过",
                ).joinToString(" · "))
                if (person.chats.isNotEmpty()) Muted("出现在：${person.chats.joinToString("、")}", Modifier.padding(horizontal = 24.dp))
            }

            SectionHeader("TA 是谁")
            Panel(padding = 12.dp) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    RELATIONS.forEach { r ->
                        FilterChip(
                            selected = relation == r, onClick = { relation = if (relation == r) "" else r },
                            label = { Text(r) },
                            colors = FilterChipDefaults.filterChipColors(selectedContainerColor = RoseSoft),
                        )
                    }
                }
                OutlinedTextField(
                    relation, { relation = it.take(30) }, singleLine = true, shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().padding(top = 6.dp), label = { Text("或者自己写，比如：大姨、王老师") },
                )
            }

            SectionHeader("备注（${botName()}会记住）")
            Panel(padding = 12.dp) {
                OutlinedTextField(
                    notes, { notes = it.take(500) }, shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 100.dp),
                    placeholder = { Text("比如：对花生过敏；喜欢别人叫她小名；在杭州上大学") },
                )
            }

            if (person.facts.isNotEmpty()) {
                SectionHeader("${botName()}从聊天里记得的事")
                Panel(padding = 12.dp) {
                    person.facts.forEach { f ->
                        Row(Modifier.padding(vertical = 3.dp)) {
                            Text("•", color = Rose, modifier = Modifier.padding(end = 8.dp))
                            Text(f, style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}
