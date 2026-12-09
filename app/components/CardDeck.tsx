/**
 * A vertical deck: one card fills the space, swipe up for the next and down
 * for the previous. On the web, arrow keys and the buttons in the bar do the
 * same. The parent owns `index`; call `ref.next()` to animate forward after an
 * action.
 */
import React, {
  forwardRef,
  useImperativeHandle,
  useLayoutEffect,
  useEffect,
  useRef,
  useState,
} from "react";
import { Animated, Easing, PanResponder, Platform, Pressable, StyleSheet, Text, View } from "react-native";
import { colors, fontFamily, space } from "../theme";

export interface CardDeckHandle {
  next: () => void;
  previous: () => void;
}

interface Props<T> {
  items: T[];
  index: number;
  onIndexChange: (index: number) => void;
  renderItem: (item: T, active: boolean) => React.ReactNode;
  keyOf: (item: T) => string;
  /** Shown after the last card. */
  renderEnd: () => React.ReactNode;
  toolbar?: React.ReactNode;
}

const DISMISS_FRACTION = 0.22;
const VELOCITY = 0.6;
const DURATION = 180;

function CardDeckInner<T>(
  { items, index, onIndexChange, renderItem, keyOf, renderEnd, toolbar }: Props<T>,
  ref: React.Ref<CardDeckHandle>
) {
  const [height, setHeight] = useState(0);
  const y = useRef(new Animated.Value(0)).current;
  const state = useRef({ index, count: items.length, height, onIndexChange, animating: false });
  state.current = { ...state.current, index, count: items.length, height, onIndexChange };

  // The new card arrives at the centre; reset the offset before paint. The key
  // matters too: when a finished card is removed, the index stays the same.
  const currentKey = index < items.length ? keyOf(items[index]) : "__end";
  useLayoutEffect(() => {
    y.setValue(0);
    state.current.animating = false;
  }, [index, currentKey, y]);

  const go = (direction: 1 | -1) => {
    const s = state.current;
    const target = s.index + direction;
    if (s.animating || target < 0 || target > s.count) {
      Animated.spring(y, { toValue: 0, useNativeDriver: Platform.OS !== "web" }).start();
      return;
    }
    s.animating = true;
    Animated.timing(y, {
      toValue: -direction * (s.height || 600),
      duration: DURATION,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: Platform.OS !== "web",
    }).start(() => s.onIndexChange(target));
  };

  useImperativeHandle(ref, () => ({ next: () => go(1), previous: () => go(-1) }));

  const pan = useRef(
    PanResponder.create({
      onMoveShouldSetPanResponder: (_, g) => Math.abs(g.dy) > 10 && Math.abs(g.dy) > Math.abs(g.dx) * 1.5,
      onPanResponderMove: (_, g) => y.setValue(g.dy),
      onPanResponderRelease: (_, g) => {
        const limit = (state.current.height || 600) * DISMISS_FRACTION;
        if (g.dy < -limit || (g.vy < -VELOCITY && g.dy < 0)) go(1);
        else if (g.dy > limit || (g.vy > VELOCITY && g.dy > 0)) go(-1);
        else Animated.spring(y, { toValue: 0, useNativeDriver: Platform.OS !== "web" }).start();
      },
      onPanResponderTerminate: () =>
        Animated.spring(y, { toValue: 0, useNativeDriver: Platform.OS !== "web" }).start(),
    })
  ).current;

  // Keyboard on the web: arrow keys or j/k, unless the user is typing.
  useEffect(() => {
    if (Platform.OS !== "web") return;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (e.key === "ArrowDown" || e.key === "j") go(1);
      if (e.key === "ArrowUp" || e.key === "k") go(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const slot = (i: number) => {
    if (i < 0 || i > items.length) return null;
    const offset = (i - index) * height;
    const content = i === items.length ? renderEnd() : renderItem(items[i], i === index);
    const key = i === items.length ? "__end" : keyOf(items[i]);
    return (
      <Animated.View
        key={key}
        pointerEvents={i === index ? "auto" : "none"}
        aria-hidden={i !== index}
        importantForAccessibility={i === index ? "auto" : "no-hide-descendants"}
        style={[StyleSheet.absoluteFill, styles.slot, { transform: [{ translateY: Animated.add(y, offset) }] }]}
        {...(i === index ? pan.panHandlers : {})}
      >
        {content}
      </Animated.View>
    );
  };

  return (
    <View style={styles.flex}>
      <View style={styles.bar}>
        <View style={styles.flex}>{toolbar}</View>
        <Text style={styles.count} accessibilityLabel={`Card ${Math.min(index + 1, items.length)} of ${items.length}`}>
          {items.length ? `${Math.min(index + 1, items.length)} / ${items.length}` : ""}
        </Text>
        <Pressable accessibilityRole="button" accessibilityLabel="Previous card" onPress={() => go(-1)} disabled={index === 0} style={styles.nav} hitSlop={8}>
          <Text style={[styles.navText, index === 0 && styles.dim]}>↑</Text>
        </Pressable>
        <Pressable accessibilityRole="button" accessibilityLabel="Next card" onPress={() => go(1)} disabled={index >= items.length} style={styles.nav} hitSlop={8}>
          <Text style={[styles.navText, index >= items.length && styles.dim]}>↓</Text>
        </Pressable>
      </View>
      <View style={[styles.flex, styles.clip]} onLayout={(e) => setHeight(e.nativeEvent.layout.height)}>
        {height > 0 ? [slot(index - 1), slot(index), slot(index + 1)] : null}
      </View>
    </View>
  );
}

const CardDeck = forwardRef(CardDeckInner) as <T>(
  props: Props<T> & { ref?: React.Ref<CardDeckHandle> }
) => React.ReactElement;
export default CardDeck;

const styles = StyleSheet.create({
  flex: { flex: 1 },
  clip: { overflow: "hidden" },
  slot: { padding: space.sm },
  bar: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
  },
  count: { fontFamily, fontSize: 12, color: colors.textSecondary },
  nav: { paddingHorizontal: space.sm, paddingVertical: 2 },
  navText: { fontFamily, fontSize: 18, color: colors.textPrimary },
  dim: { color: colors.border },
});
