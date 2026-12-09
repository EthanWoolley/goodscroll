import React, { useEffect, useRef, useState } from "react";
import { Platform, Share, View } from "react-native";
import * as Clipboard from "expo-clipboard";
import { api, errorMessage } from "../../api/client";
import Markdown from "../../components/Markdown";
import { Button, Empty, ErrorText, Gap, Loading, Notice, Screen, T } from "../../components/ui";
import { useServerEvent } from "../../lib/events";
import { useLoad } from "../../lib/useAsync";
import { useNav, useParams } from "../../navigation";
import { colors, space } from "../../theme";

export default function DocumentScreen() {
  const nav = useNav();
  const { projectId, write } = useParams<"Document">();
  const { data, setData, loading, error, reload } = useLoad(() => api.document(projectId), [projectId]);
  const [startError, setStartError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const started = useRef(false);

  const start = async () => {
    setStartError(null);
    try {
      setData(await api.writeDocument(projectId));
    } catch (err) {
      setStartError(errorMessage(err));
    }
  };

  // Arriving from "Write it up": start once, unless a document already exists.
  useEffect(() => {
    if (write && data && !started.current && !data.document && !data.generating) {
      started.current = true;
      void start();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [write, data]);

  useServerEvent(["document_ready", "document_failed"], (d) => {
    if (d.project_id === projectId) void reload(true);
  });

  const doc = data?.document;
  const share = async () => {
    if (!doc) return;
    const text = `${doc.content}\n`;
    if (Platform.OS === "web") {
      const nav2 = globalThis.navigator as Navigator & { share?: (d: { title: string; text: string }) => Promise<void> };
      if (nav2?.share) {
        try {
          await nav2.share({ title: doc.title, text });
          return;
        } catch {
          // Cancelled or not allowed: fall back to copying.
        }
      }
      await copy();
      return;
    }
    await Share.share({ title: doc.title, message: text });
  };
  const copy = async () => {
    if (!doc) return;
    await Clipboard.setStringAsync(doc.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <Screen title={doc?.title ?? "Document"} onBack={() => nav.goBack()} scroll={!!doc}>
      {loading ? (
        <Loading />
      ) : data?.generating ? (
        <Loading label={doc ? "Rewriting… the current version stays until the new one is ready." : "Claude is writing it up. This takes a minute or two; you can leave this screen."} />
      ) : doc ? (
        <>
          {data.error ? <Notice tone="error">Rewrite failed: {data.error}</Notice> : null}
          <View style={{ flexDirection: "row", gap: space.sm, marginBottom: space.lg }}>
            <Button title="Share" small onPress={() => void share()} />
            <Button title={copied ? "Copied" : "Copy"} small variant="secondary" onPress={() => void copy()} />
            <Button title="Rewrite" small variant="secondary" onPress={() => void start()} />
          </View>
          <View style={{ borderTopWidth: 1, borderTopColor: colors.border, paddingTop: space.md }}>
            <Markdown source={doc.content} />
          </View>
          <T size={12} muted style={{ marginTop: space.lg }}>
            Written {new Date(doc.created_at).toLocaleString()}
          </T>
          <Gap />
        </>
      ) : (
        <Empty
          title="No document yet"
          body={data?.error ?? "Claude turns your answers into a brief: what you're doing, decisions made and next steps."}
          action="Write it up"
          onAction={() => void start()}
        />
      )}
      <ErrorText message={error ?? startError} />
    </Screen>
  );
}
