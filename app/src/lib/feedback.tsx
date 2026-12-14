// « Noter une remarque » : chaque écran se déclare, la remarque part avec l'écran, l'épisode et la minute.
import { useFocusEffect } from 'expo-router';
import { createContext, useCallback, useContext, useState, type ReactNode } from 'react';

type Feedback = { screen: string; setScreen: (s: string) => void };
const FeedbackContext = createContext<Feedback>({ screen: 'accueil', setScreen: () => {} });

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [screen, setScreen] = useState('accueil');
  return <FeedbackContext.Provider value={{ screen, setScreen }}>{children}</FeedbackContext.Provider>;
}

export function useFeedbackScreen() {
  return useContext(FeedbackContext);
}

/** À appeler dans chaque écran : le nom est enregistré avec la remarque. */
export function useScreenName(name: string) {
  const { setScreen } = useContext(FeedbackContext);
  useFocusEffect(useCallback(() => setScreen(name), [name, setScreen]));
}
