import React from "react";
import { createBottomTabNavigator } from "@react-navigation/bottom-tabs";
import { useNavigation, useRoute, type RouteProp } from "@react-navigation/native";
import {
  createNativeStackNavigator,
  type NativeStackNavigationProp,
} from "@react-navigation/native-stack";
import { colors, fontFamily } from "./theme";
import { useSession } from "./store/session";
import { Empty, Loading, Screen } from "./components/ui";

import SignInScreen from "./screens/auth/SignInScreen";
import SignUpScreen from "./screens/auth/SignUpScreen";
import ForgotPasswordScreen from "./screens/auth/ForgotPasswordScreen";
import WelcomeScreen from "./screens/onboarding/WelcomeScreen";
import AiSetupScreen from "./screens/onboarding/AiSetupScreen";
import InterestsScreen from "./screens/onboarding/InterestsScreen";
import FirstProjectScreen from "./screens/onboarding/FirstProjectScreen";
import FeedScreen from "./screens/FeedScreen";
import SavedScreen from "./screens/SavedScreen";
import ProjectsScreen from "./screens/projects/ProjectsScreen";
import ProjectFormScreen from "./screens/projects/ProjectFormScreen";
import ProjectDetailScreen from "./screens/projects/ProjectDetailScreen";
import ProjectCardsScreen from "./screens/projects/ProjectCardsScreen";
import ContextScreen from "./screens/projects/ContextScreen";
import DocumentScreen from "./screens/projects/DocumentScreen";
import SettingsScreen from "./screens/settings/SettingsScreen";
import FeedsScreen from "./screens/settings/FeedsScreen";
import ChangePasswordScreen from "./screens/settings/ChangePasswordScreen";
import DeleteAccountScreen from "./screens/settings/DeleteAccountScreen";

export type RootParams = {
  // Signed out
  SignIn: undefined;
  SignUp: undefined;
  ForgotPassword: { email?: string } | undefined;
  // Onboarding
  Welcome: undefined;
  AiSetup: { fromSettings?: boolean } | undefined;
  Interests: { fromSettings?: boolean } | undefined;
  FirstProject: undefined;
  // Signed in
  Tabs: undefined;
  ProjectForm: { projectId?: string } | undefined;
  ProjectDetail: { projectId: string };
  ProjectCards: { projectId: string };
  Context: { projectId: string };
  Document: { projectId: string; write?: boolean };
  Feeds: undefined;
  ChangePassword: undefined;
  DeleteAccount: undefined;
};

export type TabParams = {
  Feed: undefined;
  Projects: undefined;
  Saved: undefined;
  Settings: undefined;
};

export type Nav = NativeStackNavigationProp<RootParams>;
export const useNav = () => useNavigation<Nav>();
export function useParams<K extends keyof RootParams>() {
  return useRoute<RouteProp<RootParams, K>>().params as RootParams[K];
}

const Stack = createNativeStackNavigator<RootParams>();
const Tab = createBottomTabNavigator<TabParams>();

function Tabs() {
  return (
    <Tab.Navigator
      screenOptions={{
        headerShown: false,
        tabBarStyle: { backgroundColor: colors.surface, borderTopColor: colors.border, borderTopWidth: 1 },
        tabBarActiveTintColor: colors.textPrimary,
        tabBarInactiveTintColor: colors.textSecondary,
        tabBarLabelStyle: { fontFamily, fontSize: 13 },
        tabBarIcon: () => null,
        tabBarIconStyle: { display: "none" },
        tabBarLabelPosition: "beside-icon",
        sceneStyle: { backgroundColor: colors.background },
      }}
    >
      <Tab.Screen name="Feed" component={FeedScreen} />
      <Tab.Screen name="Projects" component={ProjectsScreen} />
      <Tab.Screen name="Saved" component={SavedScreen} />
      <Tab.Screen name="Settings" component={SettingsScreen} />
    </Tab.Navigator>
  );
}

function Offline() {
  const init = useSession((s) => s.init);
  const forget = useSession((s) => s.forget);
  return (
    <Screen scroll={false}>
      <Empty
        title="Can't reach GoodScroll"
        body="Check your connection. If it keeps happening, the server may be down."
        action="Try again"
        onAction={() => void init()}
        secondary="Sign out"
        onSecondary={() => void forget()}
      />
    </Screen>
  );
}

function Splash() {
  return (
    <Screen scroll={false}>
      <Loading />
    </Screen>
  );
}

export function RootNavigator() {
  const status = useSession((s) => s.status);
  const user = useSession((s) => s.user);
  const options = {
    headerShown: false,
    contentStyle: { backgroundColor: colors.background },
  } as const;

  if (status === "loading") return <Splash />;
  if (status === "offline") return <Offline />;

  return (
    <Stack.Navigator screenOptions={options}>
      {/* navigationKey drops a group's screens when it changes, so finishing
          onboarding on the project form lands on the tabs, not the same form. */}
      {status === "signedOut" || !user ? (
        <Stack.Group navigationKey="signedOut">
          <Stack.Screen name="SignIn" component={SignInScreen} />
          <Stack.Screen name="SignUp" component={SignUpScreen} />
          <Stack.Screen name="ForgotPassword" component={ForgotPasswordScreen} />
        </Stack.Group>
      ) : !user.onboarded ? (
        <Stack.Group navigationKey="onboarding">
          <Stack.Screen name="Welcome" component={WelcomeScreen} />
          <Stack.Screen name="AiSetup" component={AiSetupScreen} />
          <Stack.Screen name="Interests" component={InterestsScreen} />
          <Stack.Screen name="FirstProject" component={FirstProjectScreen} />
          <Stack.Screen name="ProjectForm" component={ProjectFormScreen} />
        </Stack.Group>
      ) : (
        <Stack.Group navigationKey="main">
          <Stack.Screen name="Tabs" component={Tabs} />
          <Stack.Screen name="ProjectForm" component={ProjectFormScreen} options={{ animation: "slide_from_bottom" }} />
          <Stack.Screen name="ProjectDetail" component={ProjectDetailScreen} />
          <Stack.Screen name="ProjectCards" component={ProjectCardsScreen} />
          <Stack.Screen name="Context" component={ContextScreen} />
          <Stack.Screen name="Document" component={DocumentScreen} />
          <Stack.Screen name="AiSetup" component={AiSetupScreen} />
          <Stack.Screen name="Interests" component={InterestsScreen} />
          <Stack.Screen name="Feeds" component={FeedsScreen} />
          <Stack.Screen name="ChangePassword" component={ChangePasswordScreen} />
          <Stack.Screen name="DeleteAccount" component={DeleteAccountScreen} />
        </Stack.Group>
      )}
    </Stack.Navigator>
  );
}
