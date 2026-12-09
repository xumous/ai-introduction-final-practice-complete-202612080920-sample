# Lab 03 — K-Nearest Neighbours Classifier on the Iris Dataset

## Objective

The purpose of this lab is to implement a K-Nearest Neighbours (KNN) classifier from scratch
without scikit-learn, and to evaluate how the number of neighbours K affects classification
accuracy. This exercise connects three course topics: distance metrics, supervised
classification, and empirical model evaluation.

## Method

The dataset contains 150 samples with four features (sepal length, sepal width, petal length,
petal width) and three classes. I first preprocess the data by computing the mean and standard
deviation of every feature and standardising each column, because raw petal lengths have a much
larger scale than widths and would dominate the Euclidean distance.

The distance between two samples is the Euclidean distance:

    d(a, b) = sqrt(sum((a_i - b_i)^2))

For each test sample the algorithm computes the distance to every training sample, sorts the
distances, and lets the K closest neighbours vote. Ties are broken by the smallest label. The
implementation uses nested loops inside a function, wraps file reading in try/except so that a
missing file produces a clear message, and exposes a main guard for reproducible experiments.

The evaluation protocol is a stratified 80/20 train/test split with a fixed random seed. I repeat
the experiment for K = 1, 3, 5, 7, 9 and report accuracy for each value.

## Results

The classifier reaches 96.7% accuracy with K = 3, 93.3% with K = 5, and 90.0% with K = 9.
The average accuracy over all evaluated values is 92.0%. A confusion matrix shows that the only
confusion occurs between Iris-versicolor and Iris-virginica, which overlap in petal width.
Table 1 summarises the accuracy for each K; the best configuration is K = 3.

## Analysis

The accuracy curve is non-monotonic. Small K values are sensitive to label noise, while large K
values smooth the decision boundary too aggressively and start to include samples from other
classes. K = 3 is therefore a reasonable bias-variance compromise for 120 training samples.
Standardisation improved accuracy by 4.7% compared with the unnormalised version, which confirms
that distance-based models are scale sensitive.

## Conclusion

In this lab I learned how a KNN classifier works, how to implement the Euclidean distance, and why
feature scaling matters. One limitation is that the dataset is very small, so the test split has
only 30 samples and a single misclassification changes accuracy by 3.3%. In the future I would
add cross-validation, try Manhattan distance, and compare against a decision tree baseline on a
larger dataset.
