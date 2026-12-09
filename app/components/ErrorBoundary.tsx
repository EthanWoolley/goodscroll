import React from "react";
import { View } from "react-native";
import { colors } from "../theme";
import { Button, T } from "./ui";

interface State {
  error: Error | null;
}

/** Last line of defence: a crash shows a way back instead of a blank screen. */
export default class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error("Unhandled UI error", error);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <View style={{ flex: 1, backgroundColor: colors.background, alignItems: "center", justifyContent: "center", padding: 24, gap: 16 }}>
        <T size={20} bold>
          Something went wrong
        </T>
        <T muted style={{ textAlign: "center" }}>
          The app hit an error it didn't expect. Your answers are saved.
        </T>
        <Button title="Try again" onPress={() => this.setState({ error: null })} />
      </View>
    );
  }
}
