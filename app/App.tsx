import React, { useEffect } from "react";
import { DarkTheme, NavigationContainer, type LinkingOptions } from "@react-navigation/native";
import { StatusBar } from "expo-status-bar";
import { useFonts } from "expo-font";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { View } from "react-native";
import { RootNavigator, type RootParams } from "./navigation";
import ErrorBoundary from "./components/ErrorBoundary";
import { Loading } from "./components/ui";
import { useSession } from "./store/session";
import { colors } from "./theme";

const theme = {
  ...DarkTheme,
  colors: {
    ...DarkTheme.colors,
    background: colors.background,
    card: colors.surface,
    border: colors.border,
    text: colors.textPrimary,
    primary: colors.accent,
  },
};

// Readable URLs on the web build (and deep links on phones).
const linking: LinkingOptions<RootParams> = {
  prefixes: [],
  config: {
    screens: {
      SignIn: "signin",
      SignUp: "signup",
      ForgotPassword: "reset",
      Welcome: "welcome",
      AiSetup: "setup/key",
      Interests: "setup/interests",
      FirstProject: "setup/project",
      Tabs: { path: "", screens: { Feed: "", Projects: "projects", Saved: "saved", Settings: "settings" } } as never,
      ProjectForm: "project/edit",
      ProjectDetail: "project/:projectId",
      ProjectCards: "project/:projectId/cards",
      Context: "project/:projectId/context",
      Document: "project/:projectId/document",
      Feeds: "settings/feeds",
      ChangePassword: "settings/password",
      DeleteAccount: "settings/delete",
    },
  },
};

export default function App() {
  const [fontsLoaded] = useFonts({
    "NectoMono-Regular": require("./assets/NectoMono-Regular.otf"),
  });
  const init = useSession((s) => s.init);

  useEffect(() => {
    void init();
  }, [init]);

  return (
    <SafeAreaProvider>
      <StatusBar style="light" />
      <ErrorBoundary>
        {fontsLoaded ? (
          <NavigationContainer theme={theme} linking={linking} documentTitle={{ formatter: () => "GoodScroll" }}>
            <RootNavigator />
          </NavigationContainer>
        ) : (
          <View style={{ flex: 1, backgroundColor: colors.background }}>
            <Loading />
          </View>
        )}
      </ErrorBoundary>
    </SafeAreaProvider>
  );
}
