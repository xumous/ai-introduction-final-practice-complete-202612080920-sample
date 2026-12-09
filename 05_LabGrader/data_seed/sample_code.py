"""Lab 03 - K-Nearest Neighbours classifier implemented from scratch.

The module loads the Iris dataset from a CSV file, standardises the features,
runs a KNN classifier for several values of K, and prints the accuracy. It is
intentionally dependency free so that every step can be explained in class.
"""

import csv
import math
import random


def load_dataset(path):
    """Read the Iris CSV file and return (features, labels).

    Why: keeping IO in a separate function makes the algorithm testable and
    lets the caller handle a missing file with one clear error message.
    """
    features = []
    labels = []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            for row in reader:
                if not row or len(row) < 5:
                    continue
                features.append([float(value) for value in row[:4]])
                labels.append(row[4].strip())
    except OSError as error:
        raise RuntimeError("Cannot read dataset: " + str(error)) from error
    return features, labels


def standardize(features):
    """Return z-score standardised features and the per-column statistics.

    Why: KNN compares raw distances, so a feature with a large range would
    dominate. (x - mean) / std puts every column on the same scale.
    """
    if not features:
        return [], [], []
    columns = len(features[0])
    means = []
    stds = []
    for index in range(columns):
        values = [row[index] for row in features]
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        std = math.sqrt(variance) or 1.0
        means.append(mean)
        stds.append(std)
    scaled = []
    for row in features:
        scaled.append([(row[index] - means[index]) / stds[index] for index in range(columns)])
    return scaled, means, stds


def euclidean_distance(a, b):
    """Euclidean distance between two equally sized vectors.

    Knowledge: the formula sqrt(sum((a_i - b_i)^2)) is the L2 norm of the
    difference vector; it is computed with a loop so students can trace it.
    """
    total = 0.0
    for index in range(len(a)):
        difference = a[index] - b[index]
        total += difference * difference
    return math.sqrt(total)


def predict_one(train_x, train_y, sample, k):
    """Predict the label of one sample with a KNN vote.

    Why: sorting all distances and taking the first k neighbours is the most
    direct implementation; ties are resolved deterministically by label order.
    """
    distances = []
    for index, row in enumerate(train_x):
        distances.append((euclidean_distance(row, sample), train_y[index]))
    distances.sort(key=lambda pair: pair[0])
    votes = {}
    for _, label in distances[:k]:
        votes[label] = votes.get(label, 0) + 1
    best_label = None
    best_count = -1
    for label, count in votes.items():
        if count > best_count or (count == best_count and label < best_label):
            best_label = label
            best_count = count
    return best_label


def evaluate(train_x, train_y, test_x, test_y, k):
    """Return the accuracy of KNN for a given K.

    The loop is explicit rather than vectorised so that the cost of KNN
    (O(n_train * n_test * d)) is visible during the lab discussion.
    """
    correct = 0
    for index, sample in enumerate(test_x):
        prediction = predict_one(train_x, train_y, sample, k)
        if prediction == test_y[index]:
            correct += 1
    return correct / len(test_x) if test_x else 0.0


def train_test_split(features, labels, ratio=0.8, seed=42):
    """Shuffle and split the dataset into train and test partitions."""
    random.seed(seed)
    order = list(range(len(features)))
    random.shuffle(order)
    cut = int(len(order) * ratio)
    train_idx = order[:cut]
    test_idx = order[cut:]
    train_x = [features[i] for i in train_idx]
    train_y = [labels[i] for i in train_idx]
    test_x = [features[i] for i in test_idx]
    test_y = [labels[i] for i in test_idx]
    return train_x, train_y, test_x, test_y


def main():
    """Run the full experiment for several K values."""
    features, labels = load_dataset("iris.csv")
    scaled, _, _ = standardize(features)
    train_x, train_y, test_x, test_y = train_test_split(scaled, labels)
    results = {}
    for k in (1, 3, 5, 7, 9):
        accuracy = evaluate(train_x, train_y, test_x, test_y, k)
        results[k] = accuracy
        print("k =", k, "accuracy =", round(accuracy * 100, 1), "%")
    best_k = max(results, key=results.get)
    print("best k =", best_k, "with accuracy", round(results[best_k] * 100, 1), "%")


if __name__ == "__main__":
    main()
