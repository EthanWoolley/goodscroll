/**
 * Small key-value store for secrets (the session token and the Anthropic key).
 * Native builds use the device keychain via expo-secure-store. The web build
 * has no keychain, so it falls back to localStorage in that browser.
 */
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

const isWeb = Platform.OS === "web";

export async function getItem(key: string): Promise<string | null> {
  if (isWeb) {
    try {
      return globalThis.localStorage?.getItem(key) ?? null;
    } catch {
      return null;
    }
  }
  try {
    return await SecureStore.getItemAsync(key);
  } catch {
    return null;
  }
}

export async function setItem(key: string, value: string): Promise<void> {
  if (isWeb) {
    try {
      globalThis.localStorage?.setItem(key, value);
    } catch {
      // Private mode or blocked storage: the value lasts for this session only.
    }
    return;
  }
  await SecureStore.setItemAsync(key, value);
}

export async function deleteItem(key: string): Promise<void> {
  if (isWeb) {
    try {
      globalThis.localStorage?.removeItem(key);
    } catch {
      // Nothing stored, nothing to remove.
    }
    return;
  }
  await SecureStore.deleteItemAsync(key);
}

export const KEYS = {
  token: "goodscroll.token",
  anthropicKey: "goodscroll.anthropicKey",
} as const;
