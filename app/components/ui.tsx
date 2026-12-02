/** Shared building blocks. Square corners, mono type, dark surfaces. */
import React from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type KeyboardTypeOptions,
  type StyleProp,
  type TextInputProps,
  type TextStyle,
  type ViewStyle,
  KeyboardAvoidingView,
  Platform,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { colors, fontFamily, space } from "../theme";

export function T({
  children,
  style,
  muted,
  size = 15,
  bold,
  numberOfLines,
  selectable,
}: {
  children: React.ReactNode;
  style?: StyleProp<TextStyle>;
  muted?: boolean;
  size?: number;
  bold?: boolean;
  numberOfLines?: number;
  selectable?: boolean;
}) {
  return (
    <Text
      numberOfLines={numberOfLines}
      selectable={selectable}
      style={[
        {
          fontFamily,
          fontSize: size,
          lineHeight: Math.round(size * 1.45),
          color: muted ? colors.textSecondary : colors.textPrimary,
          fontWeight: bold ? "600" : "400",
        },
        style,
      ]}
    >
      {children}
    </Text>
  );
}

export function Label({ children }: { children: React.ReactNode }) {
  return <Text style={styles.label}>{children}</Text>;
}

export function Screen({
  title,
  onBack,
  right,
  children,
  scroll = true,
  padded = true,
}: {
  title?: string;
  onBack?: () => void;
  right?: React.ReactNode;
  children: React.ReactNode;
  scroll?: boolean;
  padded?: boolean;
}) {
  const insets = useSafeAreaInsets();
  const body = scroll ? (
    <ScrollView
      style={styles.flex}
      contentContainerStyle={[padded && styles.padded, { paddingBottom: space.xl + insets.bottom }]}
      keyboardShouldPersistTaps="handled"
    >
      {children}
    </ScrollView>
  ) : (
    <View style={[styles.flex, padded && styles.padded]}>{children}</View>
  );
  return (
    <KeyboardAvoidingView
      style={[styles.screen, { paddingTop: insets.top }]}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      {title || onBack || right ? (
        <View style={styles.header}>
          {onBack ? (
            <Pressable
              onPress={onBack}
              accessibilityRole="button"
              accessibilityLabel="Back"
              hitSlop={12}
              style={styles.back}
            >
              <T size={18}>‹ Back</T>
            </Pressable>
          ) : null}
          <T size={18} bold style={styles.headerTitle} numberOfLines={1}>
            {title ?? ""}
          </T>
          {right ?? null}
        </View>
      ) : null}
      {body}
    </KeyboardAvoidingView>
  );
}

type Variant = "primary" | "secondary" | "danger" | "ghost";

export function Button({
  title,
  onPress,
  variant = "primary",
  loading,
  disabled,
  style,
  small,
}: {
  title: string;
  onPress: () => void;
  variant?: Variant;
  loading?: boolean;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
  small?: boolean;
}) {
  const inactive = disabled || loading;
  const v = buttonVariants[variant];
  return (
    <Pressable
      onPress={onPress}
      disabled={inactive}
      accessibilityRole="button"
      accessibilityLabel={title}
      accessibilityState={{ disabled: !!inactive, busy: !!loading }}
      style={({ pressed }) => [
        styles.button,
        small && styles.buttonSmall,
        v.box,
        inactive && styles.buttonDisabled,
        pressed && !inactive && styles.pressed,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={v.text.color} />
      ) : (
        <Text style={[styles.buttonText, small && styles.buttonTextSmall, v.text]}>{title}</Text>
      )}
    </Pressable>
  );
}

const buttonVariants: Record<Variant, { box: ViewStyle; text: TextStyle }> = {
  primary: { box: { backgroundColor: colors.accent, borderColor: colors.accent }, text: { color: colors.background } },
  secondary: { box: { backgroundColor: colors.surfaceRaised, borderColor: colors.border }, text: { color: colors.textPrimary } },
  danger: { box: { backgroundColor: "transparent", borderColor: colors.destructive }, text: { color: colors.destructive } },
  ghost: { box: { backgroundColor: "transparent", borderColor: "transparent" }, text: { color: colors.textSecondary } },
};

export function Field({
  label,
  hint,
  error,
  multiline,
  style,
  ...props
}: TextInputProps & {
  label: string;
  hint?: string;
  error?: string | null;
  keyboardType?: KeyboardTypeOptions;
}) {
  return (
    <View style={styles.field}>
      <Label>{label}</Label>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={colors.textSecondary}
        autoCorrect={false}
        multiline={multiline}
        style={[styles.input, multiline && styles.inputMultiline, style]}
        {...props}
      />
      {hint ? <T size={12} muted style={styles.hint}>{hint}</T> : null}
      {error ? <ErrorText message={error} /> : null}
    </View>
  );
}

export function ErrorText({ message }: { message?: string | null }) {
  if (!message) return null;
  return (
    <Text accessibilityRole="alert" style={styles.error}>
      {message}
    </Text>
  );
}

export function Notice({
  children,
  action,
  onAction,
  tone = "info",
}: {
  children: React.ReactNode;
  action?: string;
  onAction?: () => void;
  tone?: "info" | "error";
}) {
  return (
    <View style={[styles.notice, tone === "error" && styles.noticeError]}>
      <T size={13} style={styles.flex}>
        {children}
      </T>
      {action && onAction ? <Button title={action} onPress={onAction} small variant="secondary" /> : null}
    </View>
  );
}

export function Checkbox({
  checked,
  onToggle,
  children,
}: {
  checked: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}) {
  return (
    <Pressable
      onPress={onToggle}
      accessibilityRole="checkbox"
      accessibilityState={{ checked }}
      style={styles.checkRow}
    >
      <View style={[styles.box, checked && styles.boxChecked]}>
        {checked ? <Text style={styles.tick}>✓</Text> : null}
      </View>
      <View style={styles.flex}>{children}</View>
    </Pressable>
  );
}

export function Chip({
  label,
  selected,
  onPress,
}: {
  label: string;
  selected?: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="checkbox"
      accessibilityState={{ checked: !!selected }}
      accessibilityLabel={label}
      style={[styles.chip, selected && styles.chipSelected]}
    >
      <Text style={[styles.chipText, selected && styles.chipTextSelected]}>{label}</Text>
    </Pressable>
  );
}

export function Row({
  title,
  subtitle,
  onPress,
  right,
  danger,
}: {
  title: string;
  subtitle?: string | null;
  onPress?: () => void;
  right?: React.ReactNode;
  danger?: boolean;
}) {
  const content = (
    <>
      <View style={styles.flex}>
        <T style={danger ? { color: colors.destructive } : undefined}>{title}</T>
        {subtitle ? (
          <T size={12} muted numberOfLines={2}>
            {subtitle}
          </T>
        ) : null}
      </View>
      {right ?? (onPress ? <T muted>›</T> : null)}
    </>
  );
  if (!onPress) return <View style={styles.row}>{content}</View>;
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={title}
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}
    >
      {content}
    </Pressable>
  );
}

export function Section({ title, children }: { title?: string; children: React.ReactNode }) {
  return (
    <View style={styles.section}>
      {title ? <Label>{title}</Label> : null}
      {children}
    </View>
  );
}

export function Loading({ label }: { label?: string }) {
  return (
    <View style={styles.center}>
      <ActivityIndicator color={colors.accent} />
      {label ? <T muted style={{ marginTop: space.md, textAlign: "center" }}>{label}</T> : null}
    </View>
  );
}

export function Empty({
  title,
  body,
  action,
  onAction,
  secondary,
  onSecondary,
}: {
  title: string;
  body?: string;
  action?: string;
  onAction?: () => void;
  secondary?: string;
  onSecondary?: () => void;
}) {
  return (
    <View style={styles.center}>
      <T size={20} bold style={{ textAlign: "center" }}>
        {title}
      </T>
      {body ? (
        <T muted style={{ textAlign: "center", marginTop: space.sm, maxWidth: 420 }}>
          {body}
        </T>
      ) : null}
      {action && onAction ? (
        <Button title={action} onPress={onAction} style={{ marginTop: space.lg, minWidth: 220 }} />
      ) : null}
      {secondary && onSecondary ? (
        <Button
          title={secondary}
          onPress={onSecondary}
          variant="ghost"
          style={{ marginTop: space.sm, minWidth: 220 }}
        />
      ) : null}
    </View>
  );
}

export function Gap({ size = space.md }: { size?: number }) {
  return <View style={{ height: size }} />;
}

export const styles = StyleSheet.create({
  flex: { flex: 1 },
  screen: { flex: 1, backgroundColor: colors.background },
  padded: { paddingHorizontal: space.md, paddingTop: space.md, width: "100%", maxWidth: 640, alignSelf: "center" },
  header: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    paddingHorizontal: space.md,
    paddingVertical: space.md,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  back: { paddingRight: space.sm },
  headerTitle: { flex: 1 },
  label: {
    fontFamily,
    fontSize: 11,
    letterSpacing: 1.2,
    textTransform: "uppercase",
    color: colors.textSecondary,
    marginBottom: space.sm,
  },
  button: {
    paddingVertical: 14,
    paddingHorizontal: 20,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
    minHeight: 48,
  },
  buttonSmall: { paddingVertical: 8, paddingHorizontal: 12, minHeight: 36 },
  buttonDisabled: { opacity: 0.4 },
  buttonText: { fontFamily, fontSize: 15, fontWeight: "600" },
  buttonTextSmall: { fontSize: 13 },
  pressed: { opacity: 0.7 },
  field: { marginBottom: space.md },
  input: {
    fontFamily,
    fontSize: 15,
    color: colors.textPrimary,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    paddingHorizontal: 14,
    paddingVertical: 12,
    minHeight: 48,
  },
  inputMultiline: { minHeight: 110, textAlignVertical: "top" },
  hint: { marginTop: space.xs },
  error: { fontFamily, fontSize: 13, color: colors.destructive, marginTop: space.sm },
  notice: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    marginBottom: space.md,
  },
  noticeError: { borderColor: colors.destructive },
  checkRow: { flexDirection: "row", gap: space.md, alignItems: "flex-start", paddingVertical: space.sm },
  box: {
    width: 22,
    height: 22,
    borderWidth: 1,
    borderColor: colors.textSecondary,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 1,
  },
  boxChecked: { backgroundColor: colors.accent, borderColor: colors.accent },
  tick: { color: colors.background, fontSize: 14, fontWeight: "700" },
  chip: {
    borderWidth: 1,
    borderColor: colors.border,
    paddingVertical: 10,
    paddingHorizontal: 14,
    backgroundColor: colors.surface,
  },
  chipSelected: { borderColor: colors.accent, backgroundColor: colors.surfaceRaised },
  chipText: { fontFamily, fontSize: 14, color: colors.textSecondary },
  chipTextSelected: { color: colors.accent },
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    paddingVertical: 14,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  section: { marginBottom: space.lg },
  center: { flex: 1, alignItems: "center", justifyContent: "center", padding: space.lg },
});
