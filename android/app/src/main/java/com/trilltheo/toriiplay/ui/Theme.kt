package com.trilltheo.toriiplay.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.material3.Icon

val BgObsidian = Color(0xFF111113)
val BgSurface = Color(0xFF18181B)
val BgCard = Color(0xFF1E1E24)
val BorderSubtle = Color(0xFF2B2B33)
val TextPrimary = Color(0xFFF4F4F5)
val TextSecondary = Color(0xFFA1A1AA)
val AccentCrimson = Color(0xFFE11D48)
val AccentCrimsonLight = Color(0xFFF43F5E)
val WatchedBg = Color(0xFF16241D)
val WatchedBorder = Color(0xFF1F3D2E)
val WatchedText = Color(0xFF86EFAC)

private val ToriiColorScheme = darkColorScheme(
    primary = AccentCrimson,
    onPrimary = Color.White,
    background = BgObsidian,
    onBackground = TextPrimary,
    surface = BgSurface,
    onSurface = TextPrimary,
    surfaceVariant = BgCard,
    onSurfaceVariant = TextSecondary,
)

@Composable
fun ToriiTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = ToriiColorScheme,
        content = content,
    )
}

/**
 * TV-remote and touch friendly button with unmistakable D-pad focus highlight.
 */
@Composable
fun FocusableButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    primary: Boolean = false,
    active: Boolean = false,
    contentPadding: PaddingValues = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
) {
    var focused by remember { mutableStateOf(false) }
    val scale by animateFloatAsState(if (focused) 1.04f else 1f, label = "btnScale")

    val bg = when {
        primary -> if (focused) AccentCrimsonLight else AccentCrimson
        active -> Color(0xFF2A1820)
        focused -> Color(0xFF2B2B34)
        else -> BgCard
    }
    val borderColor = when {
        focused -> Color.White
        active -> AccentCrimson
        primary -> Color.Transparent
        else -> BorderSubtle
    }

    Surface(
        modifier = modifier
            .scale(scale)
            .onFocusChanged { focused = it.isFocused }
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onClick)
            .focusable(),
        shape = RoundedCornerShape(10.dp),
        color = bg,
        border = BorderStroke(if (focused) 2.dp else 1.dp, borderColor),
    ) {
        Row(
            modifier = Modifier.padding(contentPadding),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (icon != null) {
                Icon(
                    imageVector = icon,
                    contentDescription = text.ifBlank { null },
                    tint = if (primary || focused) Color.White else TextPrimary,
                )
                if (text.isNotEmpty()) {
                    Spacer(Modifier.width(8.dp))
                }
            }
            if (text.isNotEmpty()) {
                Text(
                    text = text,
                    color = if (primary || focused) Color.White else TextPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }
}
