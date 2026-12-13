# FigJam sketch for subscription ranking

This is a fictional example with no measured experiment results.

```mermaid
flowchart LR
    subgraph P["01 · Постановка"]
        P1["P1 · Показать 3 из 5 подписок на главной"]
        P2["P2 · Исключить уже активные подписки"]
    end
    subgraph S["02 · Решения"]
        S1["S1 · Контроль: популярность среди подходящих подписок"]
        S2["S2 · Эксперимент: персональный скоринг CatBoost"]
    end
    subgraph D["03 · Данные"]
        D1["D1 · Показы, позиции, покупки и возвраты"]
        D2["D2 · Признаки доступны в момент скоринга"]
    end
    subgraph M["04 · Метрики"]
        M1["M1 · Чистая выручка на назначенного подходящего пользователя за 30 дней"]
        M2["M2 · Ограничители: отмены и жалобы"]
        M3["M3 · CTR по позициям для диагностики"]
    end
    subgraph V["05 · Валидация"]
        V1["V1 · A/B с рандомизацией по пользователю"]
        V2["V2 · Открыто: пороги запуска, атрибуция покупок и поздние возвраты"]
    end
    P1 --> P2
    P2 --> S1
    P2 --> S2
    D1 --> S2
    D2 --> S2
    S1 --> V1
    S2 --> V1
    V1 --> M1
    V1 --> M2
    V1 --> M3
    V1 --> V2
```

With a connected Figma MCP, ask the agent to create a FigJam draft from the Mermaid diagram and return its link. Then give that link to `figjam-to-design-doc` and ask for an ML design draft with board references.
