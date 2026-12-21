package com.trilltheo.toriiplay.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.trilltheo.toriiplay.data.AppSettings
import com.trilltheo.toriiplay.data.PlayerMode
import com.trilltheo.toriiplay.data.SourceId

@Composable
fun SettingsScreen(
    settings: AppSettings,
    isTvLayout: Boolean,
    onSettingsChange: (AppSettings) -> Unit,
    onClearHistory: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(BgObsidian)
            .verticalScroll(rememberScrollState())
            .padding(horizontal = if (isTvLayout) 28.dp else 16.dp, vertical = 20.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Text(
            text = "Настройки",
            color = TextPrimary,
            fontSize = if (isTvLayout) 26.sp else 22.sp,
            fontWeight = FontWeight.Bold,
        )

        SettingCard(
            title = "Плеер для просмотра",
            subtitle = "Встроенный ExoPlayer или открытие видео в стороннем плеере (VLC, MPV, Vimu и др.)",
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PlayerMode.entries.forEach { mode ->
                    FocusableButton(
                        text = mode.label,
                        active = settings.playerMode == mode,
                        onClick = { onSettingsChange(settings.copy(playerMode = mode)) },
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                    )
                }
            }
        }

        SettingCard(
            title = "Источник по умолчанию",
            subtitle = "Используется для поиска и онгоингов при запуске",
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SourceId.entries.forEach { src ->
                    FocusableButton(
                        text = if (src == SourceId.ALL) "Все" else src.label,
                        active = settings.defaultSource == src,
                        onClick = { onSettingsChange(settings.copy(defaultSource = src)) },
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                    )
                }
            }
        }

        SettingCard(
            title = "Качество видео по умолчанию",
            subtitle = "Предпочитаемое разрешение в плеере",
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(0 to "Авто", 1080 to "1080p", 720 to "720p", 480 to "480p").forEach { (q, lbl) ->
                    FocusableButton(
                        text = lbl,
                        active = settings.preferredQuality == q,
                        onClick = { onSettingsChange(settings.copy(preferredQuality = q)) },
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                    )
                }
            }
        }

        SettingCard(
            title = "История просмотра",
            subtitle = "Очистить список недавно просмотренных тайтлов",
        ) {
            FocusableButton(
                text = "Очистить историю",
                onClick = onClearHistory,
                contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
            )
        }
    }
}

@Composable
private fun SettingCard(
    title: String,
    subtitle: String,
    content: @Composable () -> Unit,
) {
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(12.dp),
        color = BgSurface,
    ) {
        Column(modifier = Modifier.padding(18.dp)) {
            Text(title, color = TextPrimary, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(3.dp))
            Text(subtitle, color = TextSecondary, fontSize = 12.sp)
            Spacer(Modifier.height(12.dp))
            content()
        }
    }
}
