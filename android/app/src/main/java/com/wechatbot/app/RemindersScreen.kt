@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package com.wechatbot.app

import android.Manifest
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.provider.CalendarContract
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset

// ---------------------------------------------------------------- list

private enum class KindFilter(val label: String) { All("全部"), Remind("提醒"), Task("定时任务") }

@Composable
fun RemindersScreen() {
    val app = LocalApp.current
    var pending by remember { mutableStateOf<List<Reminder>?>(null) }
    var recent by remember { mutableStateOf<List<Reminder>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var refreshing by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }
    var filter by remember { mutableStateOf(KindFilter.All) }
    var showRecent by remember { mutableStateOf(false) }

    LaunchedEffect(reload, app.remindersVersion) {
        try {
            val r = app.api.get("reminders")
            pending = r.optJSONArray("pending").mapObjects(Reminder::from)
            recent = r.optJSONArray("recent").mapObjects(Reminder::from)
            error = null
        } catch (e: Exception) {
            error = e.message
        }
        refreshing = false
    }

    Scaffold(
        topBar = { AppTopBar(stringResource(R.string.app_name), pending?.let { "${it.size} 个待发送" }) },
        floatingActionButton = {
            ExtendedFloatingActionButton(
                onClick = { app.open(Route.EditReminder(null)) },
                icon = { Icon(Icons.Filled.Add, contentDescription = null) },
                text = { Text("新建") },
                containerColor = Rose, contentColor = Color.White,
            )
        },
        contentWindowInsets = WindowInsets(0),
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        PullToRefreshBox(
            isRefreshing = refreshing, onRefresh = { refreshing = true; reload++ },
            modifier = Modifier.padding(padding).fillMaxSize(),
        ) {
            LazyColumn(Modifier.fillMaxSize()) {
                when {
                    error != null && pending == null -> item { ErrorBox(error!!) { reload++ } }
                    pending == null -> item { LoadingBox() }
                    else -> {
                        val all = pending!!
                        item {
                            Row(Modifier.padding(horizontal = 16.dp, vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                KindFilter.entries.forEach { f ->
                                    val n = when (f) {
                                        KindFilter.All -> all.size
                                        KindFilter.Remind -> all.count { !it.isTask }
                                        KindFilter.Task -> all.count { it.isTask }
                                    }
                                    FilterChip(
                                        selected = filter == f, onClick = { filter = f }, label = { Text("${f.label} $n") },
                                        colors = FilterChipDefaults.filterChipColors(selectedContainerColor = RoseSoft),
                                    )
                                }
                            }
                        }
                        val shown = all.filter {
                            filter == KindFilter.All || (filter == KindFilter.Task) == it.isTask
                        }
                        if (shown.isEmpty()) item {
                            EmptyState(
                                Icons.Filled.Notifications, "还没有${if (filter == KindFilter.Task) "定时任务" else "提醒"}",
                                "点右下角「新建」。可以发给任何好友或群，也可以从手机日历导入，或者每周几各发不同的内容。",
                            )
                        }
                        shown.groupBy { parseApiTime(it.time)?.toLocalDate() }.forEach { (day, list) ->
                            item(key = "h$day") { SectionHeader(day?.let { dayLabel(it) } ?: "其他") }
                            items(list, key = { it.id }) { r -> ReminderCard(r) { app.open(Route.EditReminder(r)) } }
                        }
                        if (recent.isNotEmpty()) {
                            item {
                                TextButton(onClick = { showRecent = !showRecent }, modifier = Modifier.padding(horizontal = 8.dp, vertical = 8.dp)) {
                                    Text(if (showRecent) "收起最近发过的" else "最近发过的（${recent.size}）")
                                    Icon(if (showRecent) Icons.Filled.KeyboardArrowUp else Icons.Filled.KeyboardArrowDown, contentDescription = null)
                                }
                            }
                            if (showRecent) items(recent, key = { "r${it.id}" }) { r -> ReminderCard(r, finished = true) {} }
                        }
                        item { Spacer(Modifier.height(96.dp)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun ReminderCard(r: Reminder, finished: Boolean = false, onClick: () -> Unit) {
    val time = parseApiTime(r.time)
    Card(
        onClick = onClick, enabled = !finished,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 4.dp),
        shape = MaterialTheme.shapes.large,
        colors = CardDefaults.cardColors(containerColor = Color.White, disabledContainerColor = Color.White.copy(alpha = 0.7f)),
    ) {
        Row(Modifier.padding(14.dp), verticalAlignment = Alignment.Top) {
            Column(Modifier.widthIn(min = 58.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(
                    if (finished) r.sent.takeLast(5).ifBlank { time?.let { hhmm(it.toLocalTime()) } ?: "" }
                    else time?.let { hhmm(it.toLocalTime()) } ?: r.display,
                    fontSize = 20.sp, fontWeight = FontWeight.SemiBold, color = if (finished) InkSoft else Ink,
                )
                if (!finished && r.repeat != "none") Text(r.repeatText, fontSize = 11.sp, color = RoseDark, maxLines = 2)
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(r.content, style = MaterialTheme.typography.bodyLarge, maxLines = 3, overflow = TextOverflow.Ellipsis,
                    color = if (finished) InkSoft else Ink)
                Spacer(Modifier.height(6.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        LetterAvatar(r.chat, 18.dp, group = r.isGroup)
                        Spacer(Modifier.width(4.dp))
                        Text(r.target, fontSize = 13.sp, color = InkSoft, maxLines = 1)
                    }
                    if (r.isTask) Tag("定时任务", PeachSoft, Color(0xFF8A4A22))
                    if (finished) Tag(
                        when (r.status) { "done" -> "已发送"; "cancelled" -> "已取消"; "failed" -> "发送失败"; else -> r.status },
                        if (r.status == "failed") Color(0xFFFDE2E2) else MintSoft,
                        if (r.status == "failed") Color(0xFFB3261E) else Color(0xFF237A6B),
                    )
                }
            }
        }
    }
}

// ---------------------------------------------------------------- editor

private enum class RepeatMode(val label: String) {
    None("不重复"), Daily("每天"), Weekdays("工作日"), Weekly("每周"), Monthly("每月"), Yearly("每年"), Custom("按星期"),
    Keep("保持不变")   // a rule this editor can't show (e.g. a lunar date): left as it is
}

private fun modeOf(repeat: String): Pair<RepeatMode, Set<Int>> = when {
    repeat == "daily" -> RepeatMode.Daily to (1..7).toSet()
    repeat == "weekdays" -> RepeatMode.Weekdays to (1..5).toSet()
    repeat == "weekly" -> RepeatMode.Weekly to emptySet()
    repeat == "monthly" -> RepeatMode.Monthly to emptySet()
    repeat == "yearly" -> RepeatMode.Yearly to emptySet()
    repeat.startsWith("days:") -> RepeatMode.Custom to repeat.removePrefix("days:").split(",").mapNotNull { it.toIntOrNull() }.toSet()
    repeat == "none" -> RepeatMode.None to emptySet()
    else -> RepeatMode.Keep to emptySet()
}

/** When it fires first, as the server will compute it (tools.align_first / next_occurrence). */
private fun firstFire(date: LocalDate, time: LocalTime, mode: RepeatMode, days: Set<Int>): LocalDateTime? {
    var t = LocalDateTime.of(date, time)
    val now = LocalDateTime.now()
    val set = when (mode) {
        RepeatMode.Weekdays -> (1..5).toSet(); RepeatMode.Custom -> days; else -> null
    }
    if (set != null && set.isEmpty()) return null
    repeat(800) {
        val ok = (set == null || t.dayOfWeek.value in set) && (mode == RepeatMode.None || !t.isBefore(now))
        if (ok) return t
        t = when (mode) {
            RepeatMode.None, RepeatMode.Keep -> return t
            RepeatMode.Yearly -> t.plusYears(1)
            RepeatMode.Weekly -> t.plusWeeks(1)
            RepeatMode.Monthly -> t.plusMonths(1)
            else -> t.plusDays(1)
        }
    }
    return null
}

/** What a new reminder starts with, e.g. when a memo is turned into a reminder. */
data class ReminderPreset(val content: String, val chat: String, val isGroup: Boolean, val mention: String)

@Composable
fun ReminderEditor(editing: Reminder?, preset: ReminderPreset? = null) {
    val app = LocalApp.current
    val context = LocalContext.current
    val start = editing?.let { parseApiTime(it.time) } ?: LocalDateTime.now().plusHours(1).withMinute(0)
    val (mode0, days0) = modeOf(editing?.repeat ?: "none")

    var kind by remember { mutableStateOf(editing?.kind ?: "remind") }
    var target by remember {
        mutableStateOf(editing?.let { Contact(it.chat, it.isGroup, "", false, "", false) }
            ?: preset?.takeIf { it.chat.isNotBlank() }?.let { Contact(it.chat, it.isGroup, "", false, "", false) })
    }
    var mention by remember {
        mutableStateOf(if (editing?.isGroup == true) editing.mention else if (preset?.isGroup == true) preset.mention else "")
    }
    var date by remember { mutableStateOf(start.toLocalDate()) }
    var time by remember { mutableStateOf(start.toLocalTime()) }
    var mode by remember { mutableStateOf(mode0) }
    val days = remember { mutableStateMapOf<Int, Boolean>().apply { days0.forEach { put(it, true) } } }
    var perDayMode by remember { mutableStateOf(false) }
    val perDay = remember { mutableStateMapOf<Int, String>() }
    var content by remember { mutableStateOf(editing?.content ?: preset?.content ?: "") }
    var eventStart by remember { mutableStateOf<LocalDateTime?>(null) }
    var offset by remember { mutableIntStateOf(15) }

    var pickingMember by remember { mutableStateOf(false) }
    var pickDate by remember { mutableStateOf(false) }
    var pickTime by remember { mutableStateOf(false) }
    var showCalendar by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }

    val chosenDays: Set<Int> = when (mode) {
        RepeatMode.Daily -> (1..7).toSet()
        RepeatMode.Weekdays -> (1..5).toSet()
        RepeatMode.Custom -> days.filterValues { it }.keys
        else -> emptySet()
    }
    val canPerDay = editing == null && mode in setOf(RepeatMode.Daily, RepeatMode.Weekdays, RepeatMode.Custom)
    val usePerDay = canPerDay && perDayMode
    val isTask = kind == "task"

    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) showCalendar = true else app.say("没有日历权限，读不了日历")
    }

    fun save() {
        val t = target
        when {
            t == null -> return app.say("先选发给谁")
            t.isGroup && mention.isBlank() -> return app.say("群里要选一个 @ 的人")
            mode == RepeatMode.Custom && chosenDays.isEmpty() -> return app.say("至少选一天")
            usePerDay && chosenDays.none { !perDay[it].isNullOrBlank() } -> return app.say("至少给一天填上内容")
            !usePerDay && content.isBlank() -> return app.say("内容不能空")
        }
        val repeat = when (mode) {
            RepeatMode.None -> "none"; RepeatMode.Daily -> "daily"; RepeatMode.Weekdays -> "weekdays"
            RepeatMode.Weekly -> "weekly"; RepeatMode.Monthly -> "monthly"; RepeatMode.Yearly -> "yearly"
            RepeatMode.Custom -> "days:" + chosenDays.sorted().joinToString(",")
            RepeatMode.Keep -> editing?.repeat ?: "none"
        }
        val body = JSONObject().put("chat", t!!.name).put("isGroup", t.isGroup).put("mention", mention.trim())
            .put("time", LocalDateTime.of(date, time).format(API_TIME)).put("kind", kind)
        if (usePerDay) {
            val m = JSONObject()
            chosenDays.sorted().forEach { d -> perDay[d]?.trim()?.takeIf { it.isNotEmpty() }?.let { m.put(d.toString(), it) } }
            body.put("perDay", m).put("content", "")
        } else {
            body.put("content", content.trim()).put("repeat", repeat)
        }
        saving = true
        app.run {
            try {
                val sameTarget = editing != null && editing.chat == t.name && editing.isGroup == t.isGroup &&
                    (!t.isGroup || editing.mention == mention.trim()) && editing.kind == kind
                if (editing != null && sameTarget) {
                    app.api.put("reminders/${editing.id}", body)
                } else {
                    if (editing != null) app.api.delete("reminders/${editing.id}")
                    val res = app.api.post("reminders", body)
                    val n = res.optJSONArray("reminders")?.length() ?: 1
                    if (n > 1) app.say("已添加 $n 个每周提醒")
                }
                if (!usePerDay) app.say(if (editing != null) "已保存" else "已添加")
                app.remindersVersion++
                app.back()
            } finally {
                saving = false
            }
        }
    }

    Scaffold(
        topBar = {
            AppTopBar(if (editing != null) "编辑" else if (preset != null) "备忘设成提醒" else "新建", back = true) {
                if (editing != null) IconButton(onClick = { confirmDelete = true }) {
                    Icon(Icons.Filled.Delete, contentDescription = "删除", tint = MaterialTheme.colorScheme.error)
                }
            }
        },
        bottomBar = {
            Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background).navigationBarsPadding().imePadding()
                .padding(horizontal = 16.dp, vertical = 10.dp)) {
                Button(onClick = { save() }, enabled = !saving, modifier = Modifier.fillMaxWidth().height(50.dp),
                    shape = MaterialTheme.shapes.medium) {
                    Text(if (editing != null) "保存修改" else if (usePerDay) "添加 ${chosenDays.count { !perDay[it].isNullOrBlank() }} 个提醒" else "添加")
                }
            }
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize().verticalScroll(rememberScrollState())) {
            // What kind
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)) {
                listOf("remind" to "提醒", "task" to "定时任务").forEachIndexed { i, (k, l) ->
                    SegmentedButton(
                        selected = kind == k, onClick = { kind = k }, shape = SegmentedButtonDefaults.itemShape(i, 2),
                        colors = SegmentedButtonDefaults.colors(activeContainerColor = RoseSoft),
                    ) { Text(l) }
                }
            }
            Muted(
                if (!isTask) "到时间${botName()}把内容原样发出去。" else "到时间${botName()}先去做这件事（比如联网查今天的折扣），再把结果发出去。",
                Modifier.padding(horizontal = 20.dp),
            )

            // Who
            SectionHeader("发给谁")
            Panel(padding = 12.dp) {
                PickerField(
                    label = if (target?.isGroup == true) "群聊" else "好友或群",
                    value = target?.let { if (it.self) "${it.name}（自己）" else it.name } ?: "点这里选择",
                    placeholder = target == null, modifier = Modifier.fillMaxWidth(),
                    leading = target?.let { t -> { LetterAvatar(t.name, 32.dp, group = t.isGroup) } },
                ) {
                    app.pickContact("发给谁") { c ->
                        if (c.name != target?.name || c.isGroup != target?.isGroup) mention = ""
                        target = c
                    }
                }
                if (target?.isGroup == true) {
                    Spacer(Modifier.height(8.dp))
                    PickerField(
                        label = "在群里 @ 谁", value = mention.ifBlank { "选择群成员" }, placeholder = mention.isBlank(),
                        modifier = Modifier.fillMaxWidth(),
                    ) { pickingMember = true }
                }
            }

            // When
            SectionHeader(if (isTask) "什么时候做" else "什么时候发")
            Panel(padding = 12.dp) {
                if (editing == null && !isTask) {
                    OutlinedButton(
                        onClick = {
                            if (ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CALENDAR) ==
                                PackageManager.PERMISSION_GRANTED) showCalendar = true
                            else permission.launch(Manifest.permission.READ_CALENDAR)
                        },
                        modifier = Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.medium,
                    ) {
                        Icon(Icons.Filled.DateRange, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("从手机日历导入")
                    }
                    Spacer(Modifier.height(10.dp))
                }
                Text("重复", style = MaterialTheme.typography.labelLarge, color = InkSoft)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(top = 4.dp)) {
                    RepeatMode.entries.filter { it != RepeatMode.Keep || mode0 == RepeatMode.Keep }.forEach { m ->
                        FilterChip(
                            selected = mode == m, onClick = { mode = m },
                            label = { Text(if (m == RepeatMode.Keep) editing?.repeatText?.ifBlank { null } ?: m.label else m.label) },
                            colors = FilterChipDefaults.filterChipColors(selectedContainerColor = RoseSoft),
                        )
                    }
                }
                if (mode == RepeatMode.Custom) {
                    Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                        (1..7).forEach { d ->
                            val on = days[d] == true
                            Box(
                                Modifier.size(38.dp).clip(CircleShape)
                                    .background(if (on) Rose else Color.White)
                                    .border(1.dp, if (on) Rose else MaterialTheme.colorScheme.outline, CircleShape)
                                    .clickable { days[d] = !on },
                                contentAlignment = Alignment.Center,
                            ) { Text(weekdayName(d).drop(1), color = if (on) Color.White else Ink, fontWeight = FontWeight.Medium) }
                        }
                    }
                }
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PickerField(
                        label = if (mode == RepeatMode.None) "日期" else "从哪天开始", value = dayLabel(date),
                        modifier = Modifier.weight(1.4f),
                    ) { pickDate = true }
                    PickerField(label = "时间", value = hhmm(time), modifier = Modifier.weight(1f)) { pickTime = true }
                }
                eventStart?.let { ev ->
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(top = 6.dp)) {
                        listOf(0 to "准时", 15 to "提前15分", 60 to "提前1小时", 1440 to "提前1天").forEach { (m, l) ->
                            FilterChip(selected = offset == m, onClick = {
                                offset = m
                                val t = ev.minusMinutes(m.toLong()); date = t.toLocalDate(); time = t.toLocalTime()
                            }, label = { Text(l) })
                        }
                    }
                }
                val first = firstFire(date, time, mode, chosenDays)
                Muted(
                    when {
                        first == null -> "选一下星期几"
                        first.isBefore(LocalDateTime.now()) -> "这个时间已经过去了"
                        mode == RepeatMode.None -> "将在 ${dayLabel(first.toLocalDate())} ${hhmm(first.toLocalTime())} ${if (isTask) "执行" else "发送"}"
                        else -> "第一次：${dayLabel(first.toLocalDate())} ${hhmm(first.toLocalTime())}"
                    },
                    Modifier.padding(top = 8.dp),
                )
            }

            // What
            SectionHeader(if (isTask) "到时候要做什么" else "提醒内容") {
                if (canPerDay) Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("每天内容不同", fontSize = 13.sp, color = InkSoft)
                    Spacer(Modifier.width(6.dp))
                    Switch(perDayMode, { perDayMode = it })
                }
            }
            Panel(padding = 12.dp) {
                if (usePerDay) {
                    Muted("每一天单独成为一个每周提醒；空着的那天不发。", Modifier.padding(bottom = 6.dp))
                    chosenDays.sorted().forEach { d ->
                        OutlinedTextField(
                            perDay[d] ?: "", { perDay[d] = it }, modifier = Modifier.fillMaxWidth().padding(vertical = 3.dp),
                            label = { Text(weekdayName(d)) }, placeholder = { Text("这一天要${if (isTask) "做" else "说"}什么") },
                            shape = MaterialTheme.shapes.medium,
                        )
                    }
                } else {
                    OutlinedTextField(
                        content, { content = it }, modifier = Modifier.fillMaxWidth().heightIn(min = 120.dp),
                        placeholder = {
                            Text(if (isTask) "例如：整理今天的重要新闻，挑 5 条，每条一句话" else "到时间${botName()}会发出的话")
                        },
                        shape = MaterialTheme.shapes.medium,
                    )
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }

    if (pickingMember) target?.let { t -> MemberPicker(t.name, onDismiss = { pickingMember = false }) { mention = it; pickingMember = false } }
    if (pickDate) DatePickDialog(date, { pickDate = false }) { date = it }
    if (pickTime) TimePickDialog(time, { pickTime = false }) { time = it }
    if (showCalendar) CalendarPicker(onDismiss = { showCalendar = false }) { ev ->
        showCalendar = false
        eventStart = ev.start
        offset = if (ev.allDay) 0 else 15
        val t = ev.start.minusMinutes(offset.toLong())
        date = t.toLocalDate(); time = t.toLocalTime(); mode = RepeatMode.None
        val loc = if (ev.location.isNotBlank()) "，地点：${ev.location}" else ""
        val whenText = if (ev.allDay) dayLabel(ev.start.toLocalDate()) else "${dayLabel(ev.start.toLocalDate())} ${hhmm(ev.start.toLocalTime())}"
        content = "${ev.title}：$whenText$loc"
    }
    if (confirmDelete && editing != null) ConfirmDialog(
        "删除这个${if (editing.isTask) "定时任务" else "提醒"}？", editing.content, "删除",
        onDismiss = { confirmDelete = false },
    ) {
        app.run {
            app.api.delete("reminders/${editing.id}")
            app.say("已删除")
            app.remindersVersion++
            app.back()
        }
    }
}

/** People seen in this group (from the chat history), plus typing a name. */
@Composable
private fun MemberPicker(group: String, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    val app = LocalApp.current
    var members by remember { mutableStateOf<List<Person>?>(null) }
    var typed by remember { mutableStateOf("") }
    LaunchedEffect(group) {
        members = try {
            app.api.get("people").optJSONArray("people").mapObjects(Person::from)
                .filter { p -> p.chats.any { it.equals(group, true) } }
        } catch (e: Exception) {
            emptyList()
        }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("@ 群里的谁") },
        text = {
            Column {
                when {
                    members == null -> LoadingBox()
                    members!!.isEmpty() -> Muted("还没见过这个群里的人发言，直接输入名字吧。")
                    else -> LazyColumn(Modifier.heightIn(max = 320.dp)) {
                        items(members!!) { p ->
                            ListRow(
                                p.name, p.relation.ifBlank { null }, onClick = { onPick(p.name) },
                                leading = { LetterAvatar(p.name, 34.dp, highlight = p.isOwner) },
                            )
                        }
                    }
                }
                OutlinedTextField(typed, { typed = it }, singleLine = true, modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                    label = { Text("或者输入群里显示的名字") })
            }
        },
        confirmButton = { TextButton(enabled = typed.isNotBlank(), onClick = { onPick(typed.trim()) }) { Text("确定") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("取消") } },
    )
}

// ---------------------------------------------------------------- calendar

data class CalEvent(val title: String, val start: LocalDateTime, val allDay: Boolean, val location: String)

/** Upcoming events from the phone's calendars (CalendarContract), next `days` days. */
fun readCalendar(context: Context, days: Int = 60): List<CalEvent> {
    val now = System.currentTimeMillis()
    val builder = CalendarContract.Instances.CONTENT_URI.buildUpon()
    ContentUris.appendId(builder, now - 3_600_000)
    ContentUris.appendId(builder, now + days * 86_400_000L)
    val projection = arrayOf(
        CalendarContract.Instances.TITLE, CalendarContract.Instances.BEGIN,
        CalendarContract.Instances.ALL_DAY, CalendarContract.Instances.EVENT_LOCATION,
    )
    val out = mutableListOf<CalEvent>()
    context.contentResolver.query(builder.build(), projection, null, null,
        "${CalendarContract.Instances.BEGIN} ASC")?.use { c ->
        while (c.moveToNext()) {
            val allDay = c.getInt(2) == 1
            val begin = Instant.ofEpochMilli(c.getLong(1))
            // All-day events are stored at UTC midnight; use 09:00 local on that date.
            val start = if (allDay) begin.atZone(ZoneOffset.UTC).toLocalDate().atTime(9, 0)
            else begin.atZone(ZoneId.systemDefault()).toLocalDateTime()
            out += CalEvent(c.getString(0) ?: "（无标题）", start, allDay, c.getString(3) ?: "")
        }
    }
    return out
}

@Composable
private fun CalendarPicker(onDismiss: () -> Unit, onPick: (CalEvent) -> Unit) {
    val context = LocalContext.current
    val events = remember { runCatching { readCalendar(context) }.getOrElse { emptyList() } }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("选一个日历事件") },
        text = {
            if (events.isEmpty()) Muted("接下来 60 天的日历里没有事件。")
            else LazyColumn(Modifier.heightIn(max = 440.dp)) {
                events.groupBy { it.start.toLocalDate() }.forEach { (day, list) ->
                    item { Text(dayLabel(day), style = MaterialTheme.typography.labelLarge, color = RoseDark,
                        modifier = Modifier.padding(top = 10.dp, bottom = 2.dp)) }
                    items(list) { ev ->
                        Row(Modifier.fillMaxWidth().clickable { onPick(ev) }.padding(vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            Text(if (ev.allDay) "全天" else hhmm(ev.start.toLocalTime()), color = InkSoft,
                                modifier = Modifier.widthIn(min = 48.dp))
                            Column(Modifier.weight(1f)) {
                                Text(ev.title, fontWeight = FontWeight.Medium)
                                if (ev.location.isNotBlank()) Muted(ev.location, maxLines = 1)
                            }
                        }
                        HorizontalDivider(color = Line)
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("关闭") } },
    )
}
