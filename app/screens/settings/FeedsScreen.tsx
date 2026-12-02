import React, { useState } from "react";
import { api, type RssFeed } from "../../api/client";
import { Button, Empty, ErrorText, Field, Gap, Loading, Row, Screen, Section, T } from "../../components/ui";
import { confirm } from "../../lib/confirm";
import { useAction, useLoad } from "../../lib/useAsync";
import { useNav } from "../../navigation";
import { space } from "../../theme";

export default function FeedsScreen() {
  const nav = useNav();
  const { data, setData, loading, error } = useLoad(() => api.rssFeeds());
  const [url, setUrl] = useState("");
  const add = useAction();
  const del = useAction();

  const submit = () =>
    void add.run(async () => {
      const feed = await api.addRssFeed(url.trim());
      setData([...(data ?? []), feed]);
      setUrl("");
    });

  const remove = async (feed: RssFeed) => {
    if (await confirm("Remove feed?", feed.title ?? feed.url, "Remove")) {
      await del.run(async () => {
        await api.deleteRssFeed(feed.id);
        setData((data ?? []).filter((f) => f.id !== feed.id));
      });
    }
  };

  return (
    <Screen title="RSS feeds" onBack={() => nav.goBack()}>
      <T muted style={{ marginBottom: space.lg }}>
        Articles from these feeds appear every few cards. Paste the feed's address, usually ending
        in /feed, /rss or .xml.
      </T>
      <Field
        label="Feed URL"
        value={url}
        onChangeText={setUrl}
        placeholder="https://example.com/feed"
        autoCapitalize="none"
        keyboardType="url"
        inputMode="url"
        onSubmitEditing={submit}
        error={add.error}
      />
      <Button title="Add feed" onPress={submit} loading={add.busy} disabled={!url.trim()} />
      <Gap size={space.lg} />
      <Section title="Your feeds">
        {loading ? (
          <Loading />
        ) : !data?.length ? (
          <Empty title="No feeds yet" />
        ) : (
          data.map((f) => (
            <Row
              key={f.id}
              title={f.title ?? f.url}
              subtitle={f.title ? f.url : null}
              right={<Button title="Remove" small variant="ghost" onPress={() => void remove(f)} />}
            />
          ))
        )}
      </Section>
      <ErrorText message={error ?? del.error} />
    </Screen>
  );
}
