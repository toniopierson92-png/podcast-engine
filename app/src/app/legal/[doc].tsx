// Textes légaux. PROVISOIRES : la structure est en place, le contenu juridique reste à rédiger et faire valider
// avant la sortie publique (les passages entre crochets sont à compléter).
import { router, useLocalSearchParams } from 'expo-router';
import { ScrollView, View } from 'react-native';

import { ChevronDown } from '@/components/icons';
import { IconButton, Screen, Text } from '@/components/ui';
import { useScreenName } from '@/lib/feedback';
import { C } from '@/lib/theme';

const DOCS: Record<string, { title: string; sections: [string, string][] }> = {
  mentions: {
    title: 'Mentions légales',
    sections: [
      ['Éditeur', '[Nom ou raison sociale], [forme juridique], [adresse], [numéro SIREN/RCS]. Directeur de la publication : [nom].'],
      ['Contact', '[adresse e-mail de contact]'],
      ['Hébergement', '[Nom de l’hébergeur], [adresse].'],
      ['Contenus générés', 'Les épisodes sont générés par intelligence artificielle à partir de recherches en ligne. Ils sont signalés comme tels dans l’appli.'],
    ],
  },
  cgu: {
    title: 'Conditions d’utilisation',
    sections: [
      ['Objet', 'Ombrevoix permet de créer et d’écouter des podcasts générés par intelligence artificielle. [à compléter]'],
      ['Compte', 'Tu es responsable de ton compte et de ce que tu publies. [à compléter]'],
      ['Jetons et formules', '1 jeton = 5 minutes de podcast. Les jetons mensuels ne se reportent pas d’un mois sur l’autre. [conditions de paiement, résiliation et remboursement à compléter]'],
      ['Contenus interdits', 'Sujets haineux, dangereux ou visant à nuire à une personne : ils sont refusés à la création et peuvent être signalés. Aucune imitation de la voix d’une personne réelle.'],
      ['Responsabilité', 'Les contenus générés peuvent contenir des erreurs. [à compléter]'],
    ],
  },
  confidentialite: {
    title: 'Confidentialité',
    sections: [
      ['Données collectées', 'Ton nom, tes créations, tes écoutes (position dans les épisodes), tes playlists et tes remarques. [à compléter]'],
      ['Utilisation', 'Faire fonctionner l’appli : feed, reprise de lecture, recommandations de sujets déjà traités. [à compléter]'],
      ['Sous-traitants', 'Les sujets que tu demandes sont envoyés au service d’IA qui génère les épisodes. [nom du fournisseur et pays à compléter]'],
      ['Tes droits', 'Tu peux supprimer ton compte à tout moment depuis le Profil. [contact pour l’accès et la rectification à compléter]'],
    ],
  },
};

export default function LegalScreen() {
  const { doc } = useLocalSearchParams<{ doc: string }>();
  useScreenName(`legal-${doc}`);
  const d = DOCS[doc ?? ''] ?? DOCS.mentions;
  return (
    <Screen>
      <View style={{ paddingHorizontal: 16, paddingTop: 4 }}>
        <IconButton label="Retour" onPress={() => router.back()} style={{ transform: [{ rotate: '90deg' }] }}>
          <ChevronDown />
        </IconButton>
      </View>
      <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 40, gap: 20 }}>
        <Text weight="bold" size={34} style={{ lineHeight: 38 }}>
          {d.title}
        </Text>
        <Text size={13} color={C.muted}>
          Version provisoire de la bêta.
        </Text>
        {d.sections.map(([h, t]) => (
          <View key={h} style={{ gap: 6 }}>
            <Text weight="semibold" size={17}>
              {h}
            </Text>
            <Text size={15} color={C.muted} style={{ lineHeight: 22 }}>
              {t}
            </Text>
          </View>
        ))}
      </ScrollView>
    </Screen>
  );
}
