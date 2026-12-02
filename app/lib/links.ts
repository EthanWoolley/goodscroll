import * as WebBrowser from "expo-web-browser";
import { Platform } from "react-native";

/** Open an outside link: a new tab on web, the in-app browser on phones. */
export async function openLink(url: string) {
  if (!/^https?:\/\//i.test(url)) return;
  if (Platform.OS === "web") {
    globalThis.open?.(url, "_blank", "noopener,noreferrer");
    return;
  }
  await WebBrowser.openBrowserAsync(url);
}
